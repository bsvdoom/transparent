# Transparent backend

Python HTTP-vezérlő a Raspberry Pi-n futó Snowblind-mod kijelzőjéhez.
A külön `transparent-fe` Node/böngésző frontend action/name kéréseket küld ide;
a backend indítja, nyilvántartja és kérésre leállítja a kezelt lejátszófolyamatot.
A tárak külön klónozhatók és külön Git-történetük van.

## Követelmények és működés

A [main.py](main.py) Python standard libraryt használ; [requirements.txt](requirements.txt)
jelenleg üres. Az adott médiatípushoz a Pi-n külön szükséges:

- shader: a telepítéshez illesztett kms-glsl `glsl` bináris;
- JPG kép: `fbi`, a jelenlegi parancs szerint sudo/VT hozzáféréssel;
- MP4/helyi videó és YouTube: `cvlc` (VLC), utóbbinál működő hálózati/YouTube támogatással;
- retro játék: a használt DOSBox Staging build és a jogosultan rendelkezésre álló játékfájlok.

A saját binárisok, média és játékok nincsenek ebben a tárban; verziójuk/eredetük és
jogosultságaik külön igazolandók. Nem szükséges minden lejátszó egyetlen kategóriához.
A kapcsolók, játéklista és billentyűautomatika `Transparent.evaluate` alatt találhatók.
A [dosbox-staging.conf](dosbox-staging.conf) tényleges betöltése nincs igazolva:
a program nem ad át explicit config argumentumot. A `screen` csak a start.sh útvonalhoz kell.

## Venv és indítás

Új klónhoz, alkalmas rendszer-Pythonból egyszer létrehozott helyi venv használható:

```bash
# Csak ha még nincs venv; meglévőt ne törölj vagy frissíts automatikusan.
python3 -m venv venv
# A további Python-parancsok ezzel az interpreterrel fussanak.
./venv/bin/python --version
```

Nincs szükség új Python-csomagra vagy pip installra. A venv nem izolálja a rendszerhívásokat.
[Python venv dokumentáció](https://docs.python.org/3/library/venv.html).

**Az indítás még kézi telepítési illesztést igényel.** A `main.py:home_dir`,
`shader_exe/game_exe` és médiagyökerek, valamint a [start.sh](start.sh) cd/interpreter/script
útvonalai abszolút, telepítésspecifikus értékek. Ellenőrizd őket a tényleges Pi-n;
az eredeti működési értékeket a modernizálás nem írta át. A médiakönyvtárakat a program
nem hozza létre. Az új klón nem hordozható automatikus telepítő.

Későbbi, felügyelt Pi-indítás, helyes útvonalakkal és jogosultságokkal:

```bash
cd /path/to/transparent
DISPLAY=:0 ./venv/bin/python main.py
```

A munkakönyvtár fontos: a mentés relatív `json_data.json`; az utolsó média induláskor
visszajátszható. A közvetlen indítás HTTP-portot köt és valódi lejátszót indíthat;
helyi dokumentáció-/tesztellenőrzéshez ezt ne futtasd. A start.sh screenbe indít, nem
systemd-be; [transparent.service](transparent.service) üres, működő service-telepítést nem ad.

## Konfiguráció és HTTP-szerződés

[CONFIGURATION.md](CONFIGURATION.md): alapértelmezett `TRANSPARENT_STARTUP_MODE=last`,
választható `default` mód action/name beállítással; stop-timeout alapértéke 5 másodperc,
`TRANSPARENT_STOP_TIMEOUT`-tal állítható. Explicit stop után az utolsó média emléke
megmarad, következő last induláskor újraindulhat. Lista/stop/shutdown nem ment új médiát.
Hibás induló média nem kap önkényes helyettesítést.

A HTTPServer minden IPv4 interfészen, 8765 porton figyel. GET válasz
`{"response":0}` vagy az élő kezelt PID. POST body például
`{"action":"get","name":"shader"}`; lejátszás actionje shader/image/video/youtube/game,
név a pontos listabejegyzés, YouTube mező nem üres string. Kill/shutdown létező vezérlések,
helyi próbában nem futtathatók. A frontend requestId mezője nem kerül ebbe a szerződésbe.
Siker `200/response`, hibás input `400/413`, várható műveleti hiba `500/Error`;
indult folyamat mellett mentési hiba `warning=state_save_failed`.

Kiindulási feltétel biztonságos otthoni LAN; a kód nem ad auth/TLS védelmet.
A GET/poll csak a kezelt Popen-t ellenőrzi. SIGTERM + korlátos wait van, automatikus
SIGKILL, folyamatcsoport/gyermekfa-leállítás és háttérfigyelő nincs.

## Biztonságos helyi próba és állapot

```bash
./venv/bin/python -I -B tests/test_backend_regressions.py
```

A tényleges forrást előre helyettesített média/folyamat/hálózati műveletekkel tölti be;
átmeneti fájltesztek csak saját /tmp adatokkal. A 4 / 6 lezáráskor 23 teszt sikeres volt;
dokumentáció miatt nem ismételtük meg. A main.py-t helyettesítetlenül importálni sem szabad.
Pi 4B/Raspbian OS/arch és valódi kijelző/folyamatviselkedés még nem ellenőrzött.

## Későbbi Pi-ellenőrzés

A Pi 4B Raspbian OS-verziója és 32/64 bites architektúrája még ismeretlen;
a helyi helyettesített próbák nem igazolják a valódi kijelző vagy lejátszók működését.
Felügyelt próba előtt rögzítsd az OS/architektúra és binárisok verzióját, az útvonalakat,
sudo/VT/input jogosultságokat és indulási környezetet. Mentsd a működő rendszert,
konfigurációt és állapotot; legyen konzolos visszaállítási lehetőség.

- Próbálj egy shadert, JPG képet, helyi MP4-et, YouTube-videót és retro játékot;
  ellenőrizd a kijelzőt, videó crop/ismétlést, játék mono módját és billentyűautomatikáját.
- Váltás és explicit stop után ellenőrizd a kezelt PID-et, tényleges kilépést és
  gyermekfolyamatokat, külön a sudo fbi wrappernél. Az 5 s timeout nem Pi-n mért érték;
  stop-kudarc után nem indulhat új lejátszó. Automatikus SIGKILL/gyermekfa-kill nincs.
- Ellenőrizd a last/default indulást, stop utáni last visszatöltést és a konfiguráció
  átadását a tényleges indításhoz. Hiányzó/sérült mentést és mentési hibát csak külön
  tesztadatokkal próbálj: ne induljon helyettesítő média vagy mentett get/kill/shutdown.
- A frontenddel együtt ellenőrizd a média-/játéklistákat és LED-preseteket.

A shutdown külön egyeztetett próbaablakot igényel. Az azonos nevű CAT-játékbejegyzések
névalapú API-ja továbbra sem címezi külön a második bejegyzést. HTTP body timeout és
URL-engedélylista nincs; az auth nélküli vezérlés biztonságos otthoni LAN-t feltételez.

## Licenc és eredet

[LICENSE](LICENSE): MIT, `Copyright (c) 2026 bsvdoom`. A tulajdonos nyilatkozata szerint
minden projektkódot ő írt, átvett projektkód nincs. A saját MIT csak a jogosultan
licencelhető projektkódra vonatkozhat; külső binárisokra, DOSBox/GLSL-kódra, játékokra
és médiára nem ad terjesztési engedélyt. Meglévő harmadik fél értesítései megőrzendők.

Ez a publikus tár új, egyetlen init commitot tartalmaz; a korábbi Git-előzmény nincs benne.
Korábban klónozott példányok és cache-ek ettől nem törlődnek. Ha a korábbi történetben
lévő adat még érzékeny vagy használatban van, intézd a visszavonását/cseréjét. Venv,
éles `.env`, futásállapot, helyi riport, valamint engedély nélküli média/bináris nem része
a tárnak. A telepítési útvonalak és a tényleges Pi-konfiguráció továbbra kézi illesztést igényelnek.
