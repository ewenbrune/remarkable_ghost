// Programme de la tablette pour afficher une bulle par-dessus la page, ou l'effacer.
//
//	bulle chercher PID OCTETS            adresses possibles de l'image réellement affichée
//	bulle capturer PID ADRESSE OCTETS    écran en niveaux de gris, un octet par pixel, compressé par gzip
//	bulle afficher PID ADRESSE OCTETS X Y LARGEUR HAUTEUR [X0 Y0 X1 Y1]
//	bulle couvrir  PID ADRESSE OCTETS X Y LARGEUR HAUTEUR     comme afficher, mais ne rend le stylet qu'à la fin
//	bulle effacer  PID ADRESSE OCTETS X Y LARGEUR HAUTEUR
//	bulle forcer   PID ADRESSE OCTETS X Y LARGEUR HAUTEUR     efface sans vérifier que la bulle est là
//
// L'entrée standard donne la bulle en niveaux de gris, un octet par pixel, compressée par gzip. X0 Y0 X1 Y1 est la
// zone d'une bulle précédente, qui ne bougera pas avec la page. Réponse : « fait » et le décalage restant de la page
// en pixels (« ? » si elle est vide), « absente », ou une erreur. Après « fait », la recopie continue jusqu'à la
// disparition de la barre de défilement, ou jusqu'à la fin de l'entrée standard.
//
// Compilé sur le PC par appareil/bulle.py, sans rien d'autre que la bibliothèque standard.
package main

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"os/signal"
	"runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

const (
	page          = 4096
	marge         = 4 * page // une zone d'image dépasse un peu la taille demandée
	evIocGrab     = 0x40044590
	evIocGKey     = 0x80604518 // 96 octets : un bit par touche enfoncée
	processReadv  = 376        // numéros des appels système process_vm_readv et writev sur ARM
	processWritev = 377

	largeurEcran, hauteurEcran = 1404, 1872
	peripheriqueStylet         = "/dev/input/event1"
	peripheriqueDoigts         = "/dev/input/event2"

	// Geste : il doit accélérer, sinon l'interface l'ignore ; plus court, elle y voit un appui à deux doigts, donc « annuler ».
	petit        = 60
	dureeGeste   = 350 * time.Millisecond // pour `petit` pixels
	arretGeste   = 100 * time.Millisecond // avant de lever, pour que la page ne continue pas sur sa lancée
	periode      = 12 * time.Millisecond  // comme le vrai capteur
	pause        = 400 * time.Millisecond // entre deux gestes : à 150 ms, le second se perd parfois
	apresStylet  = 900 * time.Millisecond // l'interface ignore encore les doigts juste après le départ du stylet
	recopieEcart = 2 * time.Millisecond   // sans ce répit, l'interface manque de temps et perd des gestes

	// La barre de défilement redessine la page en disparaissant, 2,7 s après le dernier geste, ou 3,5 s si la page a
	// rebondi en bas. Recopier jusqu'à ce redessin, et un peu après.
	barreAvant, barreApres = 2200 * time.Millisecond, 300 * time.Millisecond
	recopieMax             = 4500 * time.Millisecond

	// Lignes recopiées par fil d'exécution. D'un seul tenant, une grande bulle est recopiée trop lentement : l'écran
	// montre la page par endroits. Au plus 1024, limite du noyau. Deux cœurs : avec quatre fils, l'interface perd des gestes.
	morceau = 900
)

func arret(v ...any) {
	fmt.Println(v...)
	os.Exit(1)
}

func nombre(i int) int64 {
	if i >= len(os.Args) {
		arret("argument manquant")
	}
	v, e := strconv.ParseInt(os.Args[i], 0, 64)
	if e != nil {
		arret(e)
	}
	return v
}

func memoire() *os.File {
	m, e := os.Open(fmt.Sprintf("/proc/%d/mem", nombre(2)))
	if e != nil {
		arret(e)
	}
	return m
}

// estUnBloc dit si un grand bloc alloué commence à cette page, d'après son en-tête de 8 octets.
func estUnBloc(m *os.File, adresse, octets int64) bool {
	var b [8]byte
	if _, e := m.ReadAt(b[:], adresse); e != nil {
		return false
	}
	t := int64(binary.LittleEndian.Uint32(b[4:]))
	return t&7 == 2 && t > octets && t < octets+marge
}

// capturer envoie la composante la plus sombre de chaque pixel : quatre fois moins à compresser et à transmettre.
func capturer() {
	m, adresse, octets := memoire(), nombre(3), nombre(4)
	if !estUnBloc(m, adresse, octets) {
		arret("hors de l'image de l'écran")
	}
	g := make([]byte, octets)
	if _, e := m.ReadAt(g, adresse+8); e != nil {
		arret(e)
	}
	gris := make([]byte, octets/4)
	for i := range gris {
		p := g[4*i : 4*i+3 : 4*i+3]
		gris[i] = min(p[0], p[1], p[2])
	}
	z, _ := gzip.NewWriterLevel(os.Stdout, gzip.BestSpeed)
	z.Write(gris)
	z.Close()
}

func chercher() {
	m, octets := memoire(), nombre(3)
	f, e := os.Open(fmt.Sprintf("/proc/%d/maps", nombre(2)))
	if e != nil {
		arret(e)
	}
	for s := bufio.NewScanner(f); s.Scan(); {
		c := strings.Fields(s.Text())
		if len(c) != 5 || !strings.HasPrefix(c[1], "rw") {
			continue // seulement la mémoire anonyme
		}
		d, f, _ := strings.Cut(c[0], "-")
		debut, _ := strconv.ParseInt(d, 16, 64)
		fin, _ := strconv.ParseInt(f, 16, 64)
		for a := debut; a+octets < fin; a += page {
			if estUnBloc(m, a, octets) {
				fmt.Println(a)
			}
		}
	}
}

// --- Image de l'interface

type point struct{ x, y int }

type zone struct{ x0, y0, x1, y1 int }

func (z zone) contient(p point) bool {
	return z.x0 <= p.x && p.x < z.x1 && z.y0 <= p.y && p.y < z.y1
}

type image []byte // 4 octets par pixel

func (g image) sombre(p point) bool {
	i := (p.y*largeurEcran + p.x) * 4
	return min(g[i], g[i+1], g[i+2]) < 100
}

// echantillon renvoie environ 600 points d'encre, hors des bulles, de la barre d'outils et des boutons du haut.
func echantillon(g image, sauf []zone) []point {
	var points []point
	for i := 112 * largeurEcran; i < largeurEcran*hauteurEcran; i += 7 {
		if p := (point{i % largeurEcran, i / largeurEcran}); p.x >= 112 && p.x < largeurEcran-2 && g.sombre(p) && !dans(p, sauf) {
			points = append(points, p)
		}
	}
	pas := max(1, len(points)/600)
	var choisis []point
	for i := 0; i < len(points); i += pas {
		choisis = append(choisis, points[i])
	}
	return choisis
}

func dans(p point, zones []zone) bool {
	for _, z := range zones {
		if z.contient(p) {
			return true
		}
	}
	return false
}

// descente mesure de combien de pixels la page est descendue depuis l'échantillon ; faux si l'encre ne le dit pas.
// À égalité, par exemple sur une page de lignes verticales, la valeur attendue l'emporte.
func descente(points []point, g image, sauf []zone, attendue int) (int, bool) {
	mieux, part := attendue, -1.0
	for k := -1; k <= 4*petit; k++ {
		d := k - 2*petit
		if k < 0 {
			d = attendue
		}
		vus, justes := 0, 0
		for _, p := range points {
			p.y -= d
			if p.y < 112 || p.y >= hauteurEcran || dans(p, sauf) {
				continue
			}
			vus++
			if g.sombre(p) {
				justes++
			}
		}
		if vus >= 30 && float64(justes) > part*float64(vus) {
			mieux, part = d, float64(justes)/float64(vus)
		}
	}
	return mieux, part > 0.9
}

// immobile répète la mesure jusqu'à ce que la page ne bouge plus : en bas, elle rebondit comme un élastique.
func immobile(attendue int, mesurer func() (int, bool), attendre func(), vide bool) (int, bool) {
	d, sur := mesurer()
	for essai := 0; essai < 10 && !vide && !(sur && d == attendue); essai++ {
		avant, avantSur := d, sur
		attendre()
		if d, sur = mesurer(); sur && avantSur && d == avant {
			break
		}
	}
	return d, sur
}

// --- Gestes

type evenement struct {
	Secondes, Micro uint32
	Genre, Code     uint16
	Valeur          int32
}

func envoyer(f *os.File, liste ...evenement) {
	var b bytes.Buffer
	for _, e := range append(liste, evenement{}) {
		binary.Write(&b, binary.LittleEndian, e)
	}
	f.Write(b.Bytes())
}

// glisser fait descendre la page de d pixels, ou remonter si d est négatif, avec deux doigts.
func glisser(doigts *os.File, contact *int32, d int) {
	abs := func(code uint16, v int) evenement { return evenement{Genre: 3, Code: code, Valeur: int32(v)} }
	duree := dureeGeste * time.Duration(max(d, -d)) / petit
	n := int(duree / periode)
	for k := 0; k <= n+int(arretGeste/periode); k++ {
		t := min(1, float64(k)/float64(n))
		t *= t * (3 - 2*t) // départ et arrivée en douceur
		y := hauteurEcran - 1 - (1000 - int(float64(d)*t))
		var etat []evenement
		for doigt, x := range []int{502, 902} {
			etat = append(etat, abs(47, doigt))
			if k == 0 {
				*contact++ // numéros réservés : appareil/ecoute.py reconnaît ainsi nos gestes
				etat = append(etat, abs(57, int(*contact)))
			}
			etat = append(etat, abs(53, x), abs(54, y), abs(58, 60+k%3))
		}
		envoyer(doigts, etat...)
		time.Sleep(periode)
	}
	envoyer(doigts, abs(47, 0), abs(57, -1), abs(47, 1), abs(57, -1))
}

// allerRetour fait redessiner la page en la déplaçant, puis la remet en place. Renvoie le décalage restant, et faux
// si on ne sait pas le mesurer. Aucun geste ne fait moins de `petit` pixels.
func allerRetour(glisser func(int), mesurer func(attendue int) (int, bool)) (int, bool) {
	restants := 8 // gestes
	glisser(petit)
	d, sur := mesurer(petit)
	if !sur { // page vide : s'en remettre aux gestes
		glisser(-petit)
		return 0, false
	}
	// Trop près pour revenir d'un seul geste : elle a buté en bas, ou le geste s'est perdu. Essayer chaque côté.
	eloigner := func() {
		for cote := -petit; sur && d > -petit && d < petit; cote = -cote {
			if restants--; restants < 0 {
				return
			}
			geste := cote - d
			if cote*d > 0 { // du même côté : le geste serait trop court
				geste = cote
			}
			glisser(geste)
			d, sur = mesurer(d + geste)
		}
	}
	eloigner()
	for sur && d != 0 && restants > 0 {
		restants--
		eloigner()
		if !sur || d > -petit && d < petit {
			break
		}
		glisser(-d)
		d, sur = mesurer(0)
	}
	return d, sur
}

// --- Stylet

func styletProche(stylet *os.File) bool {
	var touches [96]byte
	syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGKey, uintptr(unsafe.Pointer(&touches[0])))
	return touches[320/8]&3 != 0 // pointe ou gomme
}

// lever fait croire que le stylet a quitté l'écran. Son pilote l'annonce à nouveau dès qu'il bouge.
func lever(stylet *os.File) {
	touche := func(code uint16) evenement { return evenement{Genre: 1, Code: code} }
	envoyer(stylet, touche(330), touche(320), touche(321)) // contact, pointe, gomme
}

// reserver cache le stylet à l'interface, qui ignore les doigts quand il est proche. Renvoie de quoi le lui rendre.
func reserver() func() {
	stylet, e := os.OpenFile(peripheriqueStylet, os.O_RDWR, 0)
	if e != nil {
		arret(e)
	}
	prendre := func(v uintptr) syscall.Errno {
		_, _, e := syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGrab, v)
		return e
	}
	etaitProche := styletProche(stylet)
	for essai := 0; ; essai++ {
		lever(stylet)
		if e := prendre(1); e != 0 {
			arret("stylet déjà réservé", e)
		}
		if !styletProche(stylet) {
			break // sinon son pilote l'a annoncé entre les deux, et l'interface l'a vu revenir
		}
		prendre(0)
		if essai == 50 {
			lever(stylet)
			arret("stylet trop actif")
		}
	}
	if etaitProche {
		time.Sleep(apresStylet)
	}
	return func() {
		prendre(0)
		lever(stylet)
		stylet.Close()
	}
}

// --- Bulle

type copie struct {
	fin, erreur atomic.Bool
	redessinee  atomic.Int64 // dernière fois que l'interface a redessiné sous la bulle, en ms
}

// recopier écrit un morceau de bulle en boucle dans l'image de l'interface, jusqu'à ce que `fin` soit vrai.
func (c *copie) recopier(pid, debut int64, gris []byte, largeur int) {
	type zoneMemoire struct{ base, octets uintptr }
	pixels := make([]byte, 0, 4*len(gris))
	for _, v := range gris {
		pixels = append(pixels, v, v, v, 255)
	}
	la, temoins := make([]zoneMemoire, len(gris)/largeur), []zoneMemoire{}
	var attendus []byte
	for k := range la {
		la[k] = zoneMemoire{uintptr(debut + int64(k)*largeurEcran*4), uintptr(largeur * 4)}
		if k%16 == 0 { // quelques lignes suffisent pour voir que l'interface a redessiné
			temoins = append(temoins, la[k])
			attendus = append(attendus, pixels[k*largeur*4:(k+1)*largeur*4]...)
		}
	}
	lus := make([]byte, len(attendus))
	copier := func(appel uintptr, ici []byte, la []zoneMemoire) bool {
		z := zoneMemoire{uintptr(unsafe.Pointer(&ici[0])), uintptr(len(ici))}
		n, _, e := syscall.Syscall6(appel, uintptr(pid), uintptr(unsafe.Pointer(&z)), 1,
			uintptr(unsafe.Pointer(&la[0])), uintptr(len(la)), 0)
		return e == 0 && int(n) == len(ici)
	}
	runtime.LockOSThread()
	for !c.fin.Load() {
		if !copier(processReadv, lus, temoins) {
			c.erreur.Store(true)
			return
		}
		if !bytes.Equal(lus, attendus) {
			c.redessinee.Store(time.Now().UnixMilli())
		}
		if !copier(processWritev, pixels, la) {
			c.erreur.Store(true)
			return
		}
		time.Sleep(recopieEcart)
	}
	runtime.KeepAlive(pixels)
}

// presente dit si la bulle est encore dans l'image, même si l'utilisateur a écrit un peu dessus.
func presente(g image, gris []byte, z zone) bool {
	faux, largeur := 0, z.x1-z.x0
	for i, v := range gris {
		if g.sombre(point{z.x0 + i%largeur, z.y0 + i/largeur}) != (v < 100) {
			faux++
		}
	}
	return 20*faux < len(gris)
}

func redessiner(ordre string) {
	signal.Ignore(syscall.SIGHUP, syscall.SIGPIPE) // connexion coupée : finir le geste, ne pas laisser de doigt posé
	m, pid, adresse, octets := memoire(), nombre(2), nombre(3), nombre(4)
	x, y, l, h := int(nombre(5)), int(nombre(6)), int(nombre(7)), int(nombre(8))
	bulle := zone{x, y, x + l, y + h}
	if octets != largeurEcran*hauteurEcran*4 || x < 0 || y < 0 || l <= 0 || h <= 0 || bulle.x1 > largeurEcran ||
		bulle.y1 > hauteurEcran || !estUnBloc(m, adresse, octets) {
		arret("hors de l'image de l'écran")
	}
	fixes := []zone{bulle}
	if len(os.Args) > 12 {
		fixes = append(fixes, zone{int(nombre(9)), int(nombre(10)), int(nombre(11)), int(nombre(12))})
	}
	entree := bufio.NewReader(os.Stdin)
	z, e := gzip.NewReader(entree)
	if e != nil {
		arret("bulle illisible", e)
	}
	z.Multistream(false) // ne pas attendre la suite : l'entrée reste ouverte
	gris, e := io.ReadAll(z)
	if e != nil || len(gris) != l*h {
		arret("bulle incomplète")
	}
	g := make(image, octets)
	lire := func() {
		if _, e := m.ReadAt(g, adresse+8); e != nil {
			arret(e)
		}
	}
	lire()
	if ordre == "effacer" && !presente(g, gris, bulle) {
		fmt.Println("absente")
		return
	}
	points := echantillon(g, fixes)
	doigts, e := os.OpenFile(peripheriqueDoigts, os.O_WRONLY, 0)
	if e != nil {
		arret(e)
	}
	rendre := reserver()
	var c copie
	affiche := ordre == "afficher" || ordre == "couvrir"
	if affiche {
		for haut := 0; haut < h; haut += morceau {
			go c.recopier(pid, adresse+8+int64((y+haut)*largeurEcran+x)*4, gris[haut*l:min(h, haut+morceau)*l], l)
		}
	}
	contact := int32(60000 + time.Now().UnixMilli()%4000)
	var dernier time.Time
	d, sur := allerRetour(func(d int) {
		glisser(doigts, &contact, d)
		dernier = time.Now()
	}, func(attendue int) (int, bool) {
		time.Sleep(pause)
		lire()
		return immobile(attendue, func() (int, bool) {
			return descente(points, g, fixes, attendue)
		}, func() {
			time.Sleep(pause / 2)
			lire()
		}, len(points) < 30)
	})
	if ordre == "couvrir" { // sinon, la recopie cacherait ses premiers traits
		defer rendre()
	} else {
		rendre()
	}
	switch {
	case c.erreur.Load():
		rendre()
		arret("écriture refusée")
	case sur:
		fmt.Println("fait", d)
	default:
		fmt.Println("fait ?")
	}
	if affiche {
		ferme := make(chan bool)
		go func() { io.Copy(io.Discard, entree); close(ferme) }()
		for attente := true; attente; {
			select {
			case <-ferme:
				attente = false
			case <-time.After(20 * time.Millisecond):
				vue := time.UnixMilli(c.redessinee.Load())
				barrePartie := vue.Sub(dernier) > barreAvant && time.Since(vue) > barreApres
				attente = !barrePartie && time.Since(dernier) < recopieMax
			}
		}
		c.fin.Store(true)
	}
}

func main() {
	switch ordre := strings.Join(os.Args[1:min(2, len(os.Args))], ""); ordre {
	case "chercher":
		chercher()
	case "capturer":
		capturer()
	case "afficher", "couvrir", "effacer", "forcer":
		redessiner(ordre)
	default:
		arret("commande inconnue")
	}
}
