# Backend indulási és leállítási konfiguráció

A [main.py](main.py) környezeti változókat használ; nincs új konfigurációs fájl vagy csomag. Az értékeket az aktuális indítási környezetben kell megadni. A [start.sh](start.sh) és a telepítési mód ebben a lépésben változatlan; a gépen használt indításhoz a változók átadását még igazolni kell. Az alábbi minták konfigurációértékek, nem ebben a munkamenetben futtatandó lejátszóparancsok.

| Változó | Alapérték | Használat |
| --- | --- | --- |
| `TRANSPARENT_STARTUP_MODE` | `last` | Pontosan `last` vagy `default`. Más érték: hibaüzenet, nincs automatikus média, vezérlés elérhető maradhat. |
| `TRANSPARENT_DEFAULT_ACTION` | nincs | `default` módban `shader`, `image`, `video`, `youtube` vagy `game`. |
| `TRANSPARENT_DEFAULT_NAME` | nincs | Pontos listázott név/játékbejegyzés vagy YouTube módban nem üres URL/string. Nincs új URL-engedélylista. |
| `TRANSPARENT_STOP_TIMEOUT` | `5` másodperc | Véges szám, `0 < érték <= 300`; például `8` vagy `2.5`. Hibás beállításnál rövid hibaüzenet és 5 s alapérték. |

Alapértelmezés, konfiguráció nélkül: `last`. Példa explicit beállításra:

```bash
export TRANSPARENT_STARTUP_MODE=last
export TRANSPARENT_STOP_TIMEOUT=5
```

Konfigurált alapmédia, helyettesítő nevekkel (a `pelda.glsl` csak dokumentációs minta, nem új projektmédia):

```bash
export TRANSPARENT_STARTUP_MODE=default
export TRANSPARENT_DEFAULT_ACTION=shader
export TRANSPARENT_DEFAULT_NAME=pelda.glsl
export TRANSPARENT_STOP_TIMEOUT=8
```

YouTube példa: `TRANSPARENT_DEFAULT_ACTION=youtube`, `TRANSPARENT_DEFAULT_NAME=https://example.invalid/watch?v=pelda`. Ez szándékosan nem működő mintacím. `last` módban a default mezők figyelmen kívül maradnak. A mode/name értékét nem normalizáljuk: a meglévő média- és játéknevek, mono-utótagok, szóközök megmaradnak. Játéknál a teljes listabejegyzést kell megadni, nem a mono-utótag nélküli nevet.

A mentés alaphelye továbbra a munkakönyvtár relatív `json_data.json` fájlja, tartalma az eredeti action/name kérés, extra mezőivel együtt. Nincs állapotútvonal-konfiguráció vagy könyvtárlétrehozás. Csak sikeresen létrehozott lejátszófolyamat után ment; listázás, explicit stop és shutdown nem írja felül az utolsó médiát. **Stop után a következő last indulás újraindítja a korábbi médiát**, a tulajdonosi döntés szerint.

A `startup_media` csak validált lejátszási actiont enged: mentett/configurált get/kill/shutdown nem fut le. Hiányzó/sérült/nem olvasható mentés, hibás konfiguráció vagy elérhetetlen média esetén fix, érzékeny adat nélküli stderr üzenet, nincs helyettesítő. Shader/image/video induláskor a kiválasztott fájl olvashatóságát is ellenőrzi; játék esetén csak a játékgyökér elérhetőségét, a változatlan DOSBox argumentum értelmezését a DOSBoxra hagyja. Más médialejátszók jelenlétét nem követeli meg. Hiányzó kategória listája üres, a többi listázható. A listák továbbra induláskori pillanatképek; könyvtár későbbi létrehozásához/listafrissítéshez a jelenlegi indítási viselkedés szerint újraindítás kell.

Az 5 s stop-időkorlát konzervatív helyi alapérték, **nem Pi-n mért érték**. SIGTERM után kizárólag a kezelt Popen `wait(timeout)` igazolja a kilépést; nincs automatikus SIGKILL, folyamatcsoport- vagy gyermekfa-kezelés. Timeout/hiba után a referencia megmarad, új lejátszó nem indul. GET lekérdezéskor poll alapján 0 vagy élő kezelt PID; pollhiba 500/Error, referencia megtartva. Ez nem háttérfelügyelet.

API-eredmények (`RequestHandler.do_POST/respond`):

- Sikeres lejátszófolyamat-létrehozás és mentés: `200`, `{"response":true}`; üres listázás továbbra `200`, `{"response":[]}`.
- Sikeres Popen, sikertelen mentés: `200`, `{"response":true,"warning":"state_save_failed"}`. A folyamat nyilvántartva marad; a korábbi jó mentés változatlan, újrainduláskor ezért a régebbi média térhet vissza. A warning a backend-válaszban a frontendhez is eljut; külön UI-jelzés ebben a backend-lépésben nem készült.
- Várható Popen/stop-hiba: `500`, `{"response":"Error"}`, rövid stderr okjelzéssel. Hibás kérés továbbra `400`; B12 méretkorlát felett `413`. Nincs sikeres stop visszajelzés igazolt kilépés nélkül.

Az indítási siker csak az OS-folyamat létrehozását igazolja; a kijelző, média megnyitása vagy sudo-wrapper gyermekének készenléte nincs ellenőrizve. Későbbi kilépést a következő GET/stop poll észleli. A játékfájlok DOSBoxon belüli elérhetősége, a YouTube hálózati elérhetősége és a gyermekfolyamatok sorsa Pi-próba nélkül nyitott. Shutdown sikere továbbra csak a parancs Popen-létrehozása, nem gépkikapcsolási igazolás.

A `save_state` az állapot könyvtárában `.json_data-*.tmp` fájlt készít, kiír/flush/fsync, majd `os.replace` cserét használ. A temp fájl csak a futtató felhasználónak írható/olvasható, így a csere után a mentés is ezt az új jogosultságot kapja. Hiba esetén törlést kísérel meg; tiltott törlésnél külön jelzés és maradvány lehetséges. A repository gyökerében ilyen temp fájl ignorált; az esetleges maradvány URL-t is tartalmazhat, ne publikáld. Ez nem teljes áramkimaradás-/fájlrendszer-helyreállítási garancia: a könyvtármetaadat külön fsync-je nincs bevezetve.

Hivatalos források, ellenőrizve 2026-10-06: [Python poll/wait/TimeoutExpired](https://docs.python.org/3/library/subprocess.html#subprocess.Popen.wait), [os.replace atomikus sikeres csere](https://docs.python.org/3/library/os.html#os.replace), [flush/fsync](https://docs.python.org/3/library/os.html#os.fsync), [NamedTemporaryFile](https://docs.python.org/3/library/tempfile.html#tempfile.NamedTemporaryFile), [mkstemp jogosultságok](https://docs.python.org/3/library/tempfile.html#tempfile.mkstemp). A konkrét alapértékek és API-döntések helyi projektváltozások, nem a dokumentáció előírásai.

Biztonságos helyi regressziós parancs a backend gyökerében:

```bash
./venv/bin/python -I -B tests/test_backend_regressions.py
```

A próba a tényleges main.py forrását előre helyettesített rendszerhívásokkal tölti be; csak az atomikus mentési esetek használnak valós fájlokat elkülönített /tmp könyvtárban. Közvetlen main.py/start.sh futtatás nem része a helyi próbának. A helyi Python-verzió nem a Pi-verzió vagy Pi-kompatibilitási igazolás.
