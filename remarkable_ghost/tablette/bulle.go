// Programme de la tablette pour afficher une bulle par-dessus la page.
//
//	bulle chercher PID OCTETS                  adresses possibles de l'image réellement affichée
//	bulle recopier PID ADRESSE OCTETS DEBUT PAS LARGEUR MS   recopie l'entrée standard, ligne par ligne, en boucle
//	bulle reserver STYLET                     l'interface ne voit plus le stylet, jusqu'à la fin de l'entrée standard
//
// Compilé sur le PC par appareil/bulle.py, sans rien d'autre que la bibliothèque standard.
package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

const (
	page          = 4096
	marge         = 4 * page // une zone d'image dépasse un peu la taille demandée
	dureeMax      = 5000     // ms : la boucle s'arrête toujours seule
	reserveMax    = 10 * time.Second
	evIocGrab     = 0x40044590
	evIocGKey     = 0x80604518 // 96 octets : un bit par touche enfoncée
	processWritev = 377        // numéro de l'appel système process_vm_writev sur ARM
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

func recopier() {
	pid, adresse, octets := nombre(2), nombre(3), nombre(4)
	debut, pas, largeur, ms := nombre(5), nombre(6), nombre(7), min(nombre(8), dureeMax)
	pixels, e := io.ReadAll(os.Stdin)
	n := int64(len(pixels))
	if e != nil || n == 0 || largeur <= 0 || n%largeur != 0 {
		arret("pixels incomplets")
	}
	lignes := n / largeur
	if debut < 8 || largeur > pas || debut+(lignes-1)*pas+largeur > octets+8 || !estUnBloc(memoire(), adresse, octets) {
		arret("hors de l'image de l'écran")
	}
	type zone struct{ base, octets uintptr }
	la := make([]zone, lignes)
	for k := range la {
		la[k] = zone{uintptr(adresse + debut + int64(k)*pas), uintptr(largeur)}
	}
	ici := zone{uintptr(unsafe.Pointer(&pixels[0])), uintptr(n)}
	runtime.LockOSThread()
	fmt.Println("pret")
	for fin := time.Now().Add(time.Duration(ms) * time.Millisecond); time.Now().Before(fin); {
		r, _, e := syscall.Syscall6(processWritev, uintptr(pid), uintptr(unsafe.Pointer(&ici)), 1,
			uintptr(unsafe.Pointer(&la[0])), uintptr(lignes), 0)
		if e != 0 || int64(r) != n {
			arret("écriture refusée", e)
		}
	}
	runtime.KeepAlive(pixels)
}

// lever fait croire que le stylet a quitté l'écran. Son pilote l'annonce à nouveau dès qu'il bouge.
func lever(stylet *os.File) {
	var b bytes.Buffer
	for _, e := range [][2]uint16{{1, 330}, {1, 320}, {1, 321}, {0, 0}} { // contact, pointe, gomme, fin d'état
		binary.Write(&b, binary.LittleEndian, struct {
			S, U uint32
			G, C uint16
			V    int32
		}{G: e[0], C: e[1]})
	}
	stylet.Write(b.Bytes())
}

// reserver : stylet proche, l'interface ignore les doigts. On le lui cache donc, le temps d'un geste.
func reserver() {
	if len(os.Args) < 3 {
		arret("argument manquant")
	}
	stylet, e := os.OpenFile(os.Args[2], os.O_RDWR, 0)
	if e != nil {
		arret(e)
	}
	for essai := 0; ; essai++ {
		lever(stylet)
		if _, _, e := syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGrab, 1); e != 0 {
			arret("stylet déjà réservé", e)
		}
		var touches [96]byte // si le pilote a annoncé le stylet entre les deux, l'interface l'a vu revenir
		syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGKey, uintptr(unsafe.Pointer(&touches[0])))
		if touches[320/8]&3 == 0 {
			break
		}
		syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGrab, 0)
		if essai == 50 {
			lever(stylet)
			arret("stylet trop actif")
		}
	}
	fmt.Println("pret")
	fini := make(chan bool, 1)
	go func() { io.Copy(io.Discard, os.Stdin); fini <- true }()
	select {
	case <-fini:
	case <-time.After(reserveMax):
	}
	syscall.Syscall(syscall.SYS_IOCTL, stylet.Fd(), evIocGrab, 0)
	lever(stylet)
}

func main() {
	switch {
	case len(os.Args) > 1 && os.Args[1] == "chercher":
		chercher()
	case len(os.Args) > 1 && os.Args[1] == "recopier":
		recopier()
	case len(os.Args) > 1 && os.Args[1] == "reserver":
		reserver()
	default:
		arret("commande inconnue")
	}
}
