"""Serve Mohab's sample year as the PC app and the phone app (r43). Usage: python host.py TODAY PCPORT PHONEPORT [fresh]"""
import os, sys, threading, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
os.environ["LIGHTNING_TODAY"] = sys.argv[1]; os.environ["LIGHTNING_PRICES_OFFLINE"] = "1"
import uvicorn
from lightning.bootstrap import build
from lightning.ui.web import create_app
from lightning.ui.phone.router import mount_phone
fresh = len(sys.argv) > 4

def make(phone):
    db = Path(tempfile.mkdtemp()) / "s.db"
    c = build(str(db), backup_on_start=False)
    if not fresh:
        from lightning.samples import load_mohab_2026
        os.environ["LIGHTNING_TODAY"] = "2026-10-02"
        load_mohab_2026(c)
        os.environ["LIGHTNING_TODAY"] = sys.argv[1]
        if sys.argv[1] > "2026-10-02":   # mid-October: September 3-16 again, plus more eating out (Q3)
            rows = [("03",1,12000,8,"Landlord"),("05",1,2500,31,"Toyota Finance"),("05",2,215,6,"Koshary El Tahrir"),
                    ("07",2,51,7,"Microbus"),("08",1,900,10,"Gold's Gym"),("09",2,316,5,"Souq El Obour"),
                    ("09",3,350,9,"Vodafone"),("10",1,512,6,"Talabat"),("11",2,67,7,"Microbus"),
                    ("12",1,240,12,"Netflix"),("14",2,183,6,"Koshary El Tahrir"),("14",3,99,12,"Shahid"),
                    ("16",2,86,7,"Microbus"),("06",1,1450,5,"Carrefour"),("13",1,1320,5,"Carrefour"),
                    ("11",1,690,6,"Talabat"),("13",1,940,6,"Zooba"),("15",1,780,6,"Talabat")]
            for d,a,amt,cat,who in rows:
                c.transactions.record_outflow(f"2026-10-{d}", a, amt, cat, counterparty=who)
            from lightning.core.dates import today
            print("matched", c.planning.match_payments(today()), flush=True)
    from lightning.workflows.profile_open import open_profile_tasks
    for _ in open_profile_tasks(c, wait=True): pass
    app = create_app(c)
    if not phone: return app
    mount_phone(app)
    async def wrapped(scope, receive, send):
        if scope["type"] == "http": scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return wrapped

servers = [uvicorn.Server(uvicorn.Config(make(p), host="127.0.0.1", port=int(port), log_level="warning"))
           for p, port in ((False, sys.argv[2]), (True, sys.argv[3]))]
t = threading.Thread(target=servers[0].run, daemon=True); t.start()
print("ready", flush=True)
servers[1].run()
