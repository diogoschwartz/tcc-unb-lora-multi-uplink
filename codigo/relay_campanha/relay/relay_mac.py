#!/usr/bin/env python3
"""Launch the local CSV panel controlling the relay on Pluto's ARM."""
import argparse
import os
import pathlib
import shlex
import subprocess

import relay_panel

DEFAULT_IDENTITY = pathlib.Path.home() / ".ssh" / "id_pluto"
PLUTO_PASSWORD = os.environ.get("PLUTO_PASSWORD", "")

def setup_ssh(ap, host, identity):
    identity = identity.expanduser()
    pub = identity.with_name(identity.name + ".pub")
    if not identity.exists():
        identity.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        print(f"Criando chave dedicada: {identity}")
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-f", str(identity),
                        "-N", "", "-C", "macbook-pluto"], check=True)
    if not pub.exists():
        ap.exit(1, f"Chave publica nao encontrada: {pub}\n")
    print("Vou pedir a senha do Pluto uma vez para instalar a chave publica.")
    print("Senha do Pluto: defina a variavel de ambiente PLUTO_PASSWORD")
    try:
        subprocess.run(["ssh", "-o", "PubkeyAuthentication=no", "root@" + host,
                        "umask 077; mkdir -p /root/.ssh; cat >> /root/.ssh/authorized_keys"],
                       input=pub.read_text(encoding="utf-8"), text=True, check=True)
        subprocess.run(["ssh", "-i", str(identity), "-o", "BatchMode=yes",
                        "-o", "ConnectTimeout=5", "root@" + host, "echo SSH_OK"], check=True)
    except subprocess.CalledProcessError:
        ap.exit(1, "Falha ao instalar/testar chave SSH. Confira senha, IP e modo USB NCM.\n")
    print(f"SSH_OK. Use: python3 relay_mac.py --identity {identity}")

def use_password_login():
    """Faz o ssh/scp (e o relay_panel, que herda o ambiente) usarem a senha via SSH_ASKPASS.

    Este proprio arquivo atua como askpass: quando RELAY_ASKPASS esta definido, apenas imprime a senha.
    """
    os.environ["SSH_ASKPASS"] = str(pathlib.Path(__file__).resolve())
    os.environ["SSH_ASKPASS_REQUIRE"] = "force"
    os.environ["RELAY_ASKPASS"] = "1"
    os.environ.setdefault("DISPLAY", ":0")

def main():
    if os.environ.get("RELAY_ASKPASS"):
        print(PLUTO_PASSWORD)
        return
    here = pathlib.Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pluto-host", default="192.168.2.1", help="IP do Pluto via USB NCM ou Ethernet")
    ap.add_argument("--port", type=int, default=8080, help="porta HTTP local")
    ap.add_argument("--csv", type=pathlib.Path, default=here.parent / "pass_005.csv")
    ap.add_argument("--identity", type=pathlib.Path, help="chave SSH do Mac autorizada no Pluto")
    ap.add_argument("--setup-ssh", action="store_true",
                    help="cria/instala uma chave SSH dedicada no Pluto; pede a senha uma vez")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--install", action="store_true", help="copia binário ARM e relay.conf para /root; não inicia RF")
    a = ap.parse_args()
    if not a.identity and DEFAULT_IDENTITY.exists():
        a.identity = DEFAULT_IDENTITY
    if a.setup_ssh:
        setup_ssh(ap, a.pluto_host, a.identity or DEFAULT_IDENTITY)
        return
    use_password_login()
    known_hosts = pathlib.Path("/tmp/pluto_relay_known_hosts")
    cmd = ["ssh", "-o", f"UserKnownHostsFile={known_hosts}",
           "-o", "PreferredAuthentications=publickey,password", "-o", "NumberOfPasswordPrompts=1",
           "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5"]
    if a.identity:
        cmd += ["-i", str(a.identity.expanduser())]
    if a.install:
        if not (here / "pluto_relay_arm").is_file():
            ap.error("pluto_relay_arm não encontrado nesta pasta")
        scp = ["scp", "-O"] + cmd[1:]
        try:
            subprocess.run(scp + [str(here / "pluto_relay_arm"),
                                  "root@" + a.pluto_host + ":/root/pluto_relay_arm.new"], check=True)
            subprocess.run(scp + [str(here / "relay.conf"),
                                  "root@" + a.pluto_host + ":/root/relay.conf"], check=True)
            subprocess.run(cmd + ["root@" + a.pluto_host,
                                  "mv /root/pluto_relay_arm.new /root/pluto_relay_arm"], check=True)
        except subprocess.CalledProcessError:
            ap.exit(1, "Falha ao instalar: confira IP, host conhecido e autenticação SSH (senha).\n")
    cmd += ["root@" + a.pluto_host, "/root/pluto_relay_arm", "-c", "/root/relay.conf"]
    args = ["--conf", str(here / "relay.conf"), "--cmd", shlex.join(cmd),
            "--udp-host", a.pluto_host, "--port", str(a.port)]
    if a.csv.is_file():
        args += ["--csv", str(a.csv)]
    if not a.no_browser:
        args.append("--open")
    print("O painel abre parado. Use Monitor RX ou Iniciar relay conforme o teste.")
    print("O login SSH usa a senha padrao do Pluto (ou a chave, se --identity existir).")
    relay_panel.main(args)

if __name__ == "__main__":
    main()
