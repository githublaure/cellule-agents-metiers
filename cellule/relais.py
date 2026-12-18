"""Une étape sh de workflows, liée exclusivement au bureau qui l'a créée."""
import json
import re
import socket
import sys


def adresse(cle):
    cle, port = cle.split("-")
    if not re.fullmatch("[a-f0-9]{32}", cle):
        raise ValueError("Identifiant de pilotage invalide")
    return "127.0.0.1", int(port)


if __name__ == "__main__":
    with socket.socket() as s:
        s.settimeout(620)
        s.connect(adresse(sys.argv[1]))
        s.sendall(json.dumps([sys.argv[1].split("-")[0], *sys.argv[2:]]).encode())
        s.shutdown(socket.SHUT_WR)
        with s.makefile("rb") as f:
            data = f.read()
        if not data:
            sys.exit("Pilotage interrompu")
        print(data.decode())
