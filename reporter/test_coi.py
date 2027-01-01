import copy, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import zipfile
import coi


def damage_snapshot(path):
    """Invalidate the first DEFLATE block without changing the ZIP directory."""
    with zipfile.ZipFile(path) as archive:
        member = archive.getinfo("game.json")
    with path.open("r+b") as stream:
        stream.seek(member.header_offset + 26)
        lengths = stream.read(4)
        offset = stream.tell() + int.from_bytes(lengths[:2], "little") + int.from_bytes(lengths[2:], "little")
        stream.seek(offset)
        stream.write(b"\x07")  # Reserved block type 3.


def data():
    g=dict(gameId="1",sessionId="A",date="3-4-1",tick=10)
    s=dict(quantity=12,stored=9,storageCapacity=10,produced=[999,0,0,120,0],consumed=[0,6,0,60,0])
    d=dict(game=g,products=dict(products=[dict(name="Iron",id="i")]),stats=dict(products={"i":s}),
           history_daily=dict(products={"i":dict(quantity=[10,0,9,12])}),
           history_monthly=dict(products={"i":dict(produced=[16,0,0,0,999],consumed=[0,6,6,6,0])}))
    for k in ("sources","sources_current"):
        d[k]=dict(period=k,names={"r":"Assembly"},products={"i":dict(consumed=dict(total=6,rows=[dict(recipe="r",quantity=3)]))})
    for v in d.values():
        v.update(date=g["date"],tick=g["tick"])
    return d

class Tests(unittest.TestCase):
    def test_metrics(self):
        r=next(coi.metrics(data()))
        self.assertEqual(r["values"],(0,6,-6,-0.5,16))
        self.assertEqual(r["cover"],2)
        self.assertIn("hit zero, recovered",r["flags"])
        self.assertEqual(max(r["days"]),10)
    def test_first_month(self):
        d=data()
        d["history_monthly"]["products"]["i"]=dict(produced=[55],consumed=[10])
        self.assertIsNone(next(coi.metrics(d))["cover"])
    def test_details(self):
        s=coi.render(data(),"product",["iron","i"])
        self.assertEqual(s.count("Shares omitted"),2)
        self.assertNotIn("50.0%",s)
        d=data()
        d["sources"]["products"]["i"]["consumed"]["rows"].append(dict(type="fuel",quantity=3))
        self.assertEqual(coi.render(d,"product",["iron"]).count("50.0%"),2)
        self.assertIn("made 10.0",s)
    def test_detail_dumping_explanation(self):
        d = data()
        for period in ("sources", "sources_current"):
            d[period]["products"]["i"]["consumed"]["total"] = 1
        history = d["history_monthly"]["products"]["i"]
        history["dumped"] = [0, 2]
        text = coi.render(d, "product", ["iron"])
        self.assertEqual(text.count("matches 2 dumped"), 1)
        self.assertEqual(text.count("Check disposal or rounding"), 1)
        del history["dumped"]
        self.assertEqual(coi.render(d, "product", ["iron"]).count("Check disposal or rounding"), 2)

    def test_attribution_evidence(self):
        group = dict(total=4, rows=[dict(recipe="r", machine="m", entity="e", quantity=3),
                                    dict(type="fuel", quantity=1)])
        result = coi.attribution(group, {"r": "Assembly", "m": "Workshop"})
        self.assertEqual(result.rows, [("Assembly / Workshop / e", 3, "75.0%"), ("fuel", 1, "25.0%")])
        self.assertEqual(coi.attribution(dict(total=0, rows=[]), {}).total, 0)
        self.assertIsNone(coi.attribution(None, {}).total)
        for missing in (None, -1, "3", False):
            group["rows"][0]["quantity"] = missing
            result = coi.attribution(group, {})
            self.assertIn("Shares omitted", result.warning)
            self.assertEqual([row[2] for row in result.rows], ["-", "-"])

    def test_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"test.db"
            d=data()
            self.assertIsNone(coi.record(d,db))
            d["game"]["tick"]=11
            d["stats"]["products"]["i"]["quantity"]=15
            for _ in range(2):
                old=coi.record(d,db)
                self.assertIn("12 > 15 (+3)",coi.render(d,"diff",prev=old))
            d["game"]["sessionId"]="B"
            self.assertIsNone(coi.record(d,db))
    def test_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.zip"
            coi.archive(data(),p)
            self.assertEqual(coi.capture(p),data())
    def test_capture(self):
        d=data()
        for k in coi.OPTIONAL:
            d[k]=copy.deepcopy(d["sources"])
        with patch.object(coi,"fetch",side_effect=lambda route:json.dumps(d[next(k for k,v in (coi.ROUTES | coi.OPTIONAL).items() if "api/v1/"+v==route)])):
            self.assertEqual(coi.capture(),d)
            d["stats"]["date"]="3-4-2"
            with self.assertRaises(ValueError):
                coi.capture()

if __name__=="__main__":
    unittest.main()
