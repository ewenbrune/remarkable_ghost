package main

import "testing"

// tablette simulée : une page qui bute en haut et en bas, et qui peut ignorer des gestes.
type tablette struct {
	t               *testing.T
	position        int
	haut, bas       int
	perdus          map[int]bool // numéros des gestes ignorés
	gestes, bougees int
}

func (s *tablette) glisser(d int) {
	if d > -petit && d < petit {
		s.t.Errorf("geste de %d pixels : il vaudrait « annuler »", d)
	}
	s.gestes++
	avant := s.position
	if !s.perdus[s.gestes] {
		s.position = max(s.haut, min(s.bas, s.position+d))
	}
	if s.position != avant {
		s.bougees++
	}
}

func TestAllerRetourRemetLaPage(t *testing.T) {
	for _, bas := range []int{500, 60, 59, 30, 1, 0} { // place restante sous la page
		for _, perdus := range []map[int]bool{{}, {1: true}, {2: true}, {3: true}, {1: true, 3: true}} {
			s := &tablette{t: t, haut: -1000, bas: bas, perdus: perdus}
			d, sur := allerRetour(s.glisser, func(int) (int, bool) { return s.position, true })
			if d != 0 || !sur || s.position != 0 || s.bougees < 2 {
				t.Errorf("bas %d, gestes perdus %v : page à %d après %d gestes", bas, perdus, s.position, s.gestes)
			}
		}
	}
	s := &tablette{t: t, haut: -1000, bas: 500}
	if _, sur := allerRetour(s.glisser, func(int) (int, bool) { return 0, false }); sur || s.position != 0 {
		t.Error("page vide : un aller et un retour, sans mesure")
	}
}

func pageAvec(decalage int, encre ...zone) image {
	g := make(image, largeurEcran*hauteurEcran*4)
	for i := range g {
		g[i] = 255
	}
	for _, z := range encre {
		for y := max(0, z.y0-decalage); y < min(hauteurEcran, z.y1-decalage); y++ {
			clear(g[(y*largeurEcran+z.x0)*4 : (y*largeurEcran+z.x1)*4])
		}
	}
	return g
}

func TestDescenteMesuree(t *testing.T) {
	texte := []zone{{300, 400, 900, 430}, {300, 700, 1100, 725}, {500, 1500, 700, 1520}}
	bloc, trait := []zone{{300, 300, 1100, 1100}}, []zone{{700, 0, 702, 1872}}
	bulle := []zone{{200, 650, 890, 800}} // ne bouge pas avec la page
	for _, encre := range [][]zone{texte, bloc, trait} {
		points := echantillon(pageAvec(0, encre...), bulle)
		for _, d := range []int{60, 37, 0, -60, -120} {
			if len(encre) == 1 && encre[0] == trait[0] && d != 60 {
				continue // un trait vertical ne dit rien : la valeur attendue l'emporte
			}
			g := pageAvec(d, encre...)
			for y := 650; y < 800; y++ {
				clear(g[(y*largeurEcran+200)*4 : (y*largeurEcran+890)*4])
			}
			if mesure, sur := descente(points, g, bulle, 60); mesure != d || !sur {
				t.Errorf("descente %d mesurée %d, sûre : %v", d, mesure, sur)
			}
		}
	}
	if _, sur := descente(echantillon(pageAvec(0), nil), pageAvec(0), nil, 60); sur {
		t.Error("une page vide ne se mesure pas")
	}
}

func TestBullePresente(t *testing.T) {
	z, gris := zone{200, 300, 400, 400}, make([]byte, 200*100)
	if g := pageAvec(0, z); !presente(g, gris, z) {
		t.Error("bulle non reconnue")
	}
	if presente(pageAvec(60, z), gris, z) {
		t.Error("la page a bougé, la bulle n'y est plus")
	}
}

func TestAttendLaFinDuRebond(t *testing.T) {
	type mesure struct {
		d   int
		sur bool
	}
	for _, cas := range []struct {
		suite  []mesure
		vide   bool
		d      int
		sur    bool
		nombre int
	}{
		{[]mesure{{60, true}}, false, 60, true, 1},                                             // comme prévu : aucune attente
		{[]mesure{{0, false}, {25, true}, {4, true}, {0, true}, {0, true}}, false, 0, true, 5}, // rebond
		{[]mesure{{60, false}}, true, 60, false, 1},                                            // page vide
	} {
		n := 0
		d, sur := immobile(60, func() (int, bool) { n++; return cas.suite[n-1].d, cas.suite[n-1].sur }, func() {}, cas.vide)
		if d != cas.d || sur != cas.sur || n != cas.nombre {
			t.Errorf("%v : %d, %v après %d mesures", cas, d, sur, n)
		}
	}
}
