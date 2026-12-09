"""Command line entry point:  python -m homesurv [run|init|hash-password|test-notify|wake]"""

from __future__ import annotations

import argparse
import getpass
import logging
import logging.handlers
import re
import secrets
import signal
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.toml"


def _setup_logging(log_dir: Path | None, verbose: bool) -> None:
    handlers: list[logging.Handler] = []
    if sys.stderr:  # None when started with pythonw.exe (no console)
        handlers.append(logging.StreamHandler())
    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(
            log_dir / "surveillance.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )
    logging.getLogger("waitress.queue").setLevel(logging.ERROR)


def _ask_password() -> str:
    while True:
        pwd = getpass.getpass("Nouveau mot de passe (10 caractères minimum) : ")
        if len(pwd) < 10:
            print("Trop court.")
            continue
        if getpass.getpass("Confirmez : ") != pwd:
            print("Les mots de passe ne correspondent pas.")
            continue
        return pwd


def _hash(pwd: str) -> str:
    from werkzeug.security import generate_password_hash

    return generate_password_hash(pwd)


def cmd_hash_password(_args) -> int:
    print(_hash(_ask_password()))
    return 0


def cmd_init(args) -> int:
    """Create config.toml from the example, with a password and a secret ntfy topic."""
    target = Path(args.config)
    if target.exists() and not args.force:
        print(f"{target} existe déjà (utilisez --force pour l'écraser).")
        return 1
    text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    topic = "surveillance-" + secrets.token_urlsafe(12).replace("_", "x").replace("-", "x").lower()
    text = re.sub(r'^topic = ".*"', f'topic = "{topic}"', text, count=1, flags=re.M)
    text = re.sub(r'^password_hash = ".*"', f'password_hash = "{_hash(_ask_password())}"',
                  text, count=1, flags=re.M)
    target.write_text(text, encoding="utf-8")
    print(f"\n✔ Configuration créée : {target}")
    print(f"  Sujet ntfy à ajouter dans l'app ntfy de l'iPhone : {topic}")
    print("  Pensez à renseigner public_url (adresse Tailscale de l'ordinateur).")
    return 0


def cmd_test_notify(args) -> int:
    import time

    from .config import load_config
    from .notifier import Notifier
    from .storage import now_label

    _setup_logging(None, args.verbose)
    cfg = load_config(args.config)
    n = Notifier(cfg.notify, cfg.web.public_url)
    if not n.enabled:
        print("Aucune notification configurée dans [notify].")
        return 1
    n.motion("(test) " + now_label(), None, force=True)
    time.sleep(8)  # let the background thread finish
    return 0


def cmd_wake(args) -> int:
    mac = re.sub(r"[^0-9a-fA-F]", "", args.mac)
    if len(mac) != 12:
        print("Adresse MAC invalide (ex : AA:BB:CC:DD:EE:FF)")
        return 1
    packet = b"\xff" * 6 + bytes.fromhex(mac) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for port in (9, 7):
            s.sendto(packet, (args.broadcast, port))
    print(f"Paquet Wake-on-LAN envoyé à {args.mac}")
    return 0


def cmd_run(args) -> int:
    from waitress import serve

    from .config import load_config
    from .engine import Engine
    from .power import SleepInhibitor
    from .web import create_app

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Fichier {config_path} introuvable. Lancez d'abord :  python -m homesurv init")
        return 1
    cfg = load_config(config_path)
    _setup_logging(cfg.data_dir / "logs", args.verbose)
    log = logging.getLogger("homesurv")
    if not cfg.web.password_hash:
        log.warning("Aucun mot de passe configuré : la connexion à l'interface est impossible.")

    engine = Engine(cfg)
    inhibitor = SleepInhibitor()
    if cfg.system.prevent_sleep:
        inhibitor.start()
    engine.start()

    def _stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)
    log.info("Interface web : http://%s:%s  (depuis le téléphone : %s)",
             cfg.web.host, cfg.web.port, cfg.web.public_url)
    try:
        serve(create_app(engine), host=cfg.web.host, port=cfg.web.port, threads=24,
              channel_timeout=30, ident="surveillance")
    except KeyboardInterrupt:
        pass
    finally:
        log.info("Arrêt…")
        engine.stop()
        inhibitor.stop()
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="homesurv", description="Vidéosurveillance par webcam")
    p.add_argument("-c", "--config", default=str(DEFAULT_CONFIG), help="fichier de configuration")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("run", help="démarrer la surveillance (par défaut)")
    i = sub.add_parser("init", help="créer config.toml (mot de passe + sujet ntfy)")
    i.add_argument("--force", action="store_true")
    sub.add_parser("hash-password", help="générer un hash de mot de passe")
    sub.add_parser("test-notify", help="envoyer une notification de test")
    w = sub.add_parser("wake", help="réveiller un ordinateur par Wake-on-LAN")
    w.add_argument("mac")
    w.add_argument("--broadcast", default="255.255.255.255")
    args = p.parse_args(argv)
    handlers = {
        None: cmd_run, "run": cmd_run, "init": cmd_init, "hash-password": cmd_hash_password,
        "test-notify": cmd_test_notify, "wake": cmd_wake,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
