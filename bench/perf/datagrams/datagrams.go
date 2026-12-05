package main

import (
	"fmt"
	"net"
	"os"
	"strconv"
)

func pair() (*net.UDPConn, *net.UDPConn) {
	service, err := net.ListenUDP("udp", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		panic(err)
	}
	peer, err := net.DialUDP("udp", nil, service.LocalAddr().(*net.UDPAddr))
	if err != nil {
		panic(err)
	}
	return service, peer
}

func udpRtt(rounds int) int {
	service, peer := pair()
	data := make([]byte, 64)
	buffer := make([]byte, 65536)
	ok := 0
	for i := 0; i < rounds; i++ {
		peer.Write(data)
		n, from, _ := service.ReadFromUDPAddrPort(buffer)
		service.WriteToUDPAddrPort(buffer[:n], from)
		if got, _ := peer.Read(buffer); got == 64 {
			ok++
		}
	}
	return ok
}

func udpSend(rounds int) int {
	_, peer := pair()
	data := make([]byte, 64)
	ok := 0
	for i := 0; i < rounds; i++ {
		if n, err := peer.Write(data); err == nil && n == 64 {
			ok++
		}
	}
	return ok
}

func udpRecv(rounds int) int {
	service, peer := pair()
	data := make([]byte, 64)
	buffer := make([]byte, 65536)
	bytes := 0
	for i := 0; i < rounds; i++ {
		peer.Write(data)
		n, _, _ := service.ReadFromUDPAddrPort(buffer)
		bytes += n
	}
	return bytes
}

func unixRtt(rounds int) int {
	path := "/tmp/datagrams-go.sock"
	os.Remove(path)
	listener, err := net.Listen("unix", path)
	if err != nil {
		panic(err)
	}
	defer listener.Close()
	client, err := net.Dial("unix", path)
	if err != nil {
		panic(err)
	}
	server, _ := listener.Accept()
	data := make([]byte, 64)
	buffer := make([]byte, 65536)
	ok := 0
	for i := 0; i < rounds; i++ {
		client.Write(data)
		n, _ := server.Read(buffer)
		server.Write(buffer[:n])
		if got, _ := client.Read(buffer); got == 64 {
			ok++
		}
	}
	return ok
}

func main() {
	rounds, _ := strconv.Atoi(os.Args[2])
	switch os.Args[1] {
	case "udp_rtt":
		fmt.Println(udpRtt(rounds))
	case "udp_send":
		fmt.Println(udpSend(rounds))
	case "udp_recv":
		fmt.Println(udpRecv(rounds))
	default:
		fmt.Println(unixRtt(rounds))
	}
}
