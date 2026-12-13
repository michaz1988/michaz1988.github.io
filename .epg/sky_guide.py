#!/usr/bin/env python3
"""Erzeuge einen XMLTV-Guide aus Sky Gos offener EPG-API (atlantis.epgsky.com).

Oben nur IDS und DAYS anpassen, dann:  python3 sky_guide.py
Senderliste mit allen IDs anzeigen:     python3 sky_guide.py --list
"""

# ===================== HIER EINSTELLEN =====================
# Sender-IDs (Feld "sid" aus der Senderliste, siehe --list):
IDS = ["142", "147", "105", "114"]

# Anzahl Tage ab heute (1 = nur heute):
DAYS = 3

# Ausgabedatei:
OUTPUT = "sky_guide.xml"

# Region (für die Senderliste): bouquet/subBouquet und Territory.
# DE = Deutschland (bouquet 8, subBouquet 0). Für Österreich Territory "AT".
BOUQUET, SUBBOUQUET = 8, 0
TERRITORY = "DE"

# Programm-Bilder (Cover) als <icon> einbetten? Breite in px.
INCLUDE_IMAGES = True
IMAGE_WIDTH = 400

# Sender-Logos: Sky liefert eigene Logos nur über den verschlüsselten Katalog,
# nicht über die offene API. Deshalb werden hier die Logos aus dem eigenen Repo
# (michaz1988.github.io/logos/) per sid zugeordnet. Namen frei ergänzen/ändern.
LOGO_BASE = "https://michaz1988.github.io/logos/"
TVS_BASE = "https://michaz1988.github.io/tvs-logos/"  # TV-Spielfilm-Logos (make_logos.py)
LOGOS = {
	"127": LOGO_BASE + "13thstreet.png",  # 13th Street HD
	"1150": LOGO_BASE + "3sat.png",  # 3sat HD
	"5800": LOGO_BASE + "atv.png",  # a.tv HD
	"1100": LOGO_BASE + "anixe.png",  # ANIXE HD
	"764": LOGO_BASE + "anixe.png",  # ANIXE+
	"377": LOGO_BASE + "ardalpha.png",  # ARD alpha HD
	"604": LOGO_BASE + "arte.png",  # arte HD
	"2027": LOGO_BASE + "axnblack.png",  # AXN Black HD
	"2028": LOGO_BASE + "axnwhite.png",  # AXN White HD
	"404": LOGO_BASE + "cartoonnetwork.png",  # Cartoon Network
	"28": LOGO_BASE + "cartoonito.png",  # Cartoonito
	"8676": LOGO_BASE + "comedycentral.png",  # Comedy Central
	"8652": LOGO_BASE + "comedycentral.png",  # Comedy Central HD
	"402": LOGO_BASE + "crime+investigation.png",  # Crime + Investigation
	"132": LOGO_BASE + "dazn1.png",  # DAZN 1 HD
	"122": LOGO_BASE + "dazn2.png",  # DAZN 2 HD
	"65": LOGO_BASE + "deluxemusic.png",  # DELUXE MUSIC
	"5503": LOGO_BASE + "deluxemusic.png",  # Deluxe Music HD
	"63": LOGO_BASE + "dmax.png",  # DMAX
	"5402": LOGO_BASE + "dmax.png",  # DMAX HD
	"2502": LOGO_BASE + "eurosport1.png",  # Eurosport 1 HD
	"22": LOGO_BASE + "heimatkanal.png",  # Heimatkanal
	"401": LOGO_BASE + "jukebox.png",  # Jukebox
	"1160": LOGO_BASE + "kika.png",  # KiKA HD
	"168": LOGO_BASE + "motorvision.png",  # Motorvision+
	"8678": LOGO_BASE + "mtv.png",  # MTV
	"829": LOGO_BASE + "mtv.png",  # MTV HD
	"48": LOGO_BASE + "n24doku.png",  # N24 DOKU
	"2026": LOGO_BASE + "natgeowild.png",  # NatGeo Wild HD
	"2061": LOGO_BASE + "nitro.png",  # NITRO
	"1951": LOGO_BASE + "nitro.png",  # NITRO HD
	"2090": LOGO_BASE + "ntv.png",  # ntv
	"1204": LOGO_BASE + "ntv.png",  # ntv HD
	"605": LOGO_BASE + "one.png",  # ONE HD
	"4911": LOGO_BASE + "orf1.png",  # ORF1 HD
	"609": LOGO_BASE + "phoenix.png",  # phoenix HD
	"7505": LOGO_BASE + "pro7maxx.png",  # Pro7 MAXX
	"1304": LOGO_BASE + "pro7maxx.png",  # Pro7 MAXX HD
	"5304": LOGO_BASE + "puls24.png",  # PULS 24 HD
	"3019": LOGO_BASE + "ric.png",  # RiC
	"518": LOGO_BASE + "romancetv.png",  # Romance TV HD
	"1424": LOGO_BASE + "rtl.png",  # RTL
	"1200": LOGO_BASE + "rtl.png",  # RTL HD
	"2410": LOGO_BASE + "rtl.png",  # RTL UHD
	"2080": LOGO_BASE + "rtlup.png",  # RTLup
	"1206": LOGO_BASE + "rtlup.png",  # RTLup HD
	"7500": LOGO_BASE + "sat1.png",  # SAT.1
	"7504": LOGO_BASE + "sat1gold.png",  # SAT.1 Gold
	"2500": LOGO_BASE + "sat1gold.png",  # SAT.1 Gold HD
	"1300": LOGO_BASE + "sat1.png",  # SAT.1 HD
	"776": LOGO_BASE + "sixx.png",  # SIXX
	"1303": LOGO_BASE + "sixx.png",  # SIXX HD
	"110": LOGO_BASE + "skyatlantic.png",  # Sky Atlantic HD
	"116": LOGO_BASE + "skycinemaaction.png",  # Sky Cinema Action HD
	"107": LOGO_BASE + "skycinemaclassics.png",  # Sky Cinema Classics HD
	"131": LOGO_BASE + "skycinemapremieren.png",  # Sky Cinema Premiere HD
	"13": LOGO_BASE + "skycrime.png",  # Sky Crime HD
	"112": LOGO_BASE + "skydocumentaries.png",  # Sky Documentaries HD
	"23": LOGO_BASE + "skykrimi.png",  # Sky Krimi HD
	"118": LOGO_BASE + "skynature.png",  # Sky Nature HD
	"147": LOGO_BASE + "sky1.png",  # Sky One HD
	"142": LOGO_BASE + "skyshowcase.png",  # Sky Showcase HD
	"900": LOGO_BASE + "sport1.png",  # SPORT1
	"5505": LOGO_BASE + "sport1.png",  # SPORT1 HD
	"2040": LOGO_BASE + "superrtl.png",  # SUPER RTL
	"1931": LOGO_BASE + "superrtl.png",  # SUPER RTL HD
	"734": LOGO_BASE + "tagesschau24.png",  # tagesschau24 HD
	"51": LOGO_BASE + "tele5.png",  # TELE 5
	"5401": LOGO_BASE + "tele5.png",  # TELE 5 HD
	"772": LOGO_BASE + "tlc.png",  # TLC
	"100": LOGO_BASE + "tlc.png",  # TLC HD
	"2030": LOGO_BASE + "toggoplus.png",  # TOGGO plus
	"101": LOGO_BASE + "universaltv.png",  # Universal TV HD
	"2060": LOGO_BASE + "vox.png",  # VOX
	"1201": LOGO_BASE + "vox.png",  # VOX HD
	"8820": LOGO_BASE + "voxup.png",  # VOXup
	"1207": LOGO_BASE + "voxup.png",  # VOXup HD
	"136": LOGO_BASE + "warnertvcomedy.png",  # Warner TV Comedy HD
	"140": LOGO_BASE + "warnertvfilm.png",  # Warner TV Film HD
	"123": LOGO_BASE + "warnertvserie.png",  # Warner TV Serie HD
	"7503": LOGO_BASE + "welt.png",  # WELT
	"1108": LOGO_BASE + "welt.png",  # WELT HD
	"1110": LOGO_BASE + "zdf.png",  # ZDF HD
	"8014": LOGO_BASE + "zdfneo.png",  # zdf_neo
	"1130": LOGO_BASE + "zdfneo.png",  # zdf_neo HD
	"1170": LOGO_BASE + "zdfinfo.png",  # ZDFinfo HD
	# --- ergänzt aus tv-logo/tv-logos ---
	"662": LOGO_BASE + "123-tv-de.png",  # 1-2-3.tv
	"5502": LOGO_BASE + "123-tv-de.png",  # 1-2-3.tv HD
	"7012": LOGO_BASE + "arirang-int.png",  # Arirang HD
	"3228": LOGO_BASE + "atv-at.png",  # ATV HD AT
	"3223": LOGO_BASE + "atv2-at.png",  # ATV2 HD AT
	"5001": LOGO_BASE + "bbc-news-uk.png",  # BBC News
	"2122": LOGO_BASE + "bibel-tv-de.png",  # Bibel TV
	"3224": LOGO_BASE + "bibel-tv-de.png",  # Bibel TV HD
	"6802": LOGO_BASE + "cgtn-documentary-int.png",  # CGTN Documentary HD
	"125": LOGO_BASE + "cnbc-eu.png",  # CNBC HD
	"2009": LOGO_BASE + "crime-time-de.png",  # Crime Time
	"2015": LOGO_BASE + "crime-time-de.png",  # Crime Time HD
	"826": LOGO_BASE + "das-erste-de.png",  # Das Erste HD
	"5513": LOGO_BASE + "deluxe-music-de.png",  # Deluxe Music HD Austria
	"504": LOGO_BASE + "deluxe-rap-de.png",  # Deluxe Rap
	"1449": LOGO_BASE + "deluxe-rap-de.png",  # Deluxe Rap HD
	"4914": LOGO_BASE + "df1-de.png",  # DF1 HD
	"73": LOGO_BASE + "dmax-austria-at.png",  # DMAX Austria
	"2604": LOGO_BASE + "dmf-de.png",  # DMF
	"2029": LOGO_BASE + "dokusat-de.png",  # Dokusat
	"38": LOGO_BASE + "hgtv-de.png",  # HGTV
	"9138": LOGO_BASE + "hgtv-de.png",  # HGTV HD
	"113": LOGO_BASE + "history-channel-au.png",  # HISTORY Channel HD
	"1210": LOGO_BASE + "hse-extra-de.png",  # HSE Extra
	"5501": LOGO_BASE + "hse-extra-de.png",  # HSE Extra HD
	"1104": LOGO_BASE + "hse-de.png",  # HSE HD
	"40": LOGO_BASE + "hse-de.png",  # HSE SD
	"77": LOGO_BASE + "hse-trend-de.png",  # HSE Trend SD
	"2001": LOGO_BASE + "just-cooking-de.png",  # Just Cooking
	"2011": LOGO_BASE + "just-cooking-de.png",  # Just Cooking HD
	"2022": LOGO_BASE + "just-fishing-de.png",  # Just Fishing
	"2018": LOGO_BASE + "just-fishing-de.png",  # Just Fishing HD
	"2601": LOGO_BASE + "k-tv-de.png",  # K-TV
	"5002": LOGO_BASE + "k-tv-de.png",  # K-TV HD
	"7502": LOGO_BASE + "kabel-eins-de.png",  # kabel eins
	"7509": LOGO_BASE + "kabel-eins-doku-de.png",  # kabel eins Doku
	"1306": LOGO_BASE + "kabel-eins-doku-de.png",  # Kabel Eins Doku HD
	"1302": LOGO_BASE + "kabel-eins-de.png",  # kabel eins HD
	"5302": LOGO_BASE + "kabel-eins-austria-at.png",  # kabel eins HD Austria
	"3313": LOGO_BASE + "krone-tv-at.png",  # krone.tv
	"8667": LOGO_BASE + "nick-jr-de.png",  # Nick Jr.
	"27": LOGO_BASE + "nick-toons-de.png",  # Nicktoons
	"3102": LOGO_BASE + "nitro-de.png",  # NITRO Austria
	"3021": LOGO_BASE + "ntv-de.png",  # ntv Austria
	"2008": LOGO_BASE + "one-terra-de.png",  # One TERRA
	"2014": LOGO_BASE + "one-terra-de.png",  # One TERRA HD
	"7501": LOGO_BASE + "pro-sieben-de.png",  # ProSieben
	"581": LOGO_BASE + "prosieben-austria-at.png",  # ProSieben Austria
	"1301": LOGO_BASE + "pro-sieben-de.png",  # ProSieben HD
	"5301": LOGO_BASE + "prosieben-austria-at.png",  # ProSieben HD Austria
	"578": LOGO_BASE + "puls4-at.png",  # PULS 4 Austria
	"5303": LOGO_BASE + "puls4-at.png",  # PULS 4 HD Austria
	"1103": LOGO_BASE + "qvc-de.png",  # QVC HD
	"803": LOGO_BASE + "qvc-style-de.png",  # QVC STYLE HD
	"5504": LOGO_BASE + "qvc-zwei-de.png",  # QVC ZWEI HD
	"379": LOGO_BASE + "radio-bremen-de.png",  # Radio Bremen HD
	"654": LOGO_BASE + "rbb-berlin-de.png",  # rbb Berlin HD
	"655": LOGO_BASE + "rbb-brandenburg-de.png",  # rbb Brandenburg HD
	"2047": LOGO_BASE + "regio-tv-de.png",  # Regio TV
	"1030": LOGO_BASE + "rfo-de.png",  # RFO
	"8800": LOGO_BASE + "rtl-de.png",  # RTL Austria
	"1911": LOGO_BASE + "rtl-de.png",  # RTL HD Austria
	"3229": LOGO_BASE + "rtl-up-de.png",  # RTLup Austria
	"2020": LOGO_BASE + "rtl-zwei-de.png",  # RTLZWEI
	"8810": LOGO_BASE + "rtl-zwei-de.png",  # RTLZWEI Austria
	"1205": LOGO_BASE + "rtl-zwei-de.png",  # RTLZWEI HD
	"1941": LOGO_BASE + "rtl-zwei-de.png",  # RTLZWEI HD Austria
	"1308": LOGO_BASE + "sachsen-eins-de.png",  # SACHSEN EINS
	"579": LOGO_BASE + "sat-1-de.png",  # SAT.1 A
	"7507": LOGO_BASE + "sat-1-bayern-de.png",  # SAT.1 Bayern
	"2520": LOGO_BASE + "sat-1-gold-de.png",  # SAT.1 Gold HD Austria
	"5300": LOGO_BASE + "sat-1-de.png",  # SAT.1 HD Austria
	"35": LOGO_BASE + "schlager-deluxe-de.png",  # Schlager Deluxe
	"4913": LOGO_BASE + "servus-tv-at.png",  # ServusTV HD Oesterreich
	"3106": LOGO_BASE + "shop-lc-us.png",  # Shop LC
	"1107": LOGO_BASE + "shop-lc-us.png",  # ShopLC HD
	"5309": LOGO_BASE + "sixx-austria-at.png",  # sixx AUSTRIA
	"1323": LOGO_BASE + "sixx-austria-at.png",  # sixx HD Austria
	"331": LOGO_BASE + "sky-cinema-feel-good-uk.png",  # Sky Cinema Feelgood HD
	"126": LOGO_BASE + "sky-sci-fi-de.png",  # Sky Sci-Fi HD
	"268": LOGO_BASE + "sky-sport-1-de.png",  # Sky Sport 1 HD
	"269": LOGO_BASE + "sky-sport-10-de.png",  # Sky Sport 10 HD
	"278": LOGO_BASE + "sky-sport-2-de.png",  # Sky Sport 2 HD
	"288": LOGO_BASE + "sky-sport-3-de.png",  # Sky Sport 3 HD
	"298": LOGO_BASE + "sky-sport-4-de.png",  # Sky Sport 4 HD
	"308": LOGO_BASE + "sky-sport-5-de.png",  # Sky Sport 5 HD
	"318": LOGO_BASE + "sky-sport-6-de.png",  # Sky Sport 6 HD
	"328": LOGO_BASE + "sky-sport-7-de.png",  # Sky Sport 7 HD
	"338": LOGO_BASE + "sky-sport-8-de.png",  # Sky Sport 8 HD
	"258": LOGO_BASE + "sky-sport-9-de.png",  # Sky Sport 9 HD
	"143": LOGO_BASE + "sky-sport-austria-1-de.png",  # Sky Sport Austria 1 HD
	"329": LOGO_BASE + "sky-sport-austria-2-de.png",  # Sky Sport Austria 2 HD
	"339": LOGO_BASE + "sky-sport-austria-3-de.png",  # Sky Sport Austria 3 HD
	"259": LOGO_BASE + "sky-sport-austria-4-de.png",  # Sky Sport Austria 4 HD
	"326": LOGO_BASE + "sky-sport-austria-5-de.png",  # Sky Sport Austria 5 HD
	"342": LOGO_BASE + "sky-sport-austria-6-de.png",  # Sky Sport Austria 6 HD
	"261": LOGO_BASE + "sky-sport-austria-7-de.png",  # Sky Sport Austria 7 HD
	"262": LOGO_BASE + "sky-sport-austria-8-at.png",  # Sky Sport Austria 8 HD
	"267": LOGO_BASE + "sky-sport-bundesliga-1-de.png",  # Sky Sport Bundesliga 1 HD
	"271": LOGO_BASE + "sky-sport-bundesliga-10-de.png",  # Sky Sport Bundesliga 10 HD
	"277": LOGO_BASE + "sky-sport-bundesliga-2-de.png",  # Sky Sport Bundesliga 2 HD
	"287": LOGO_BASE + "sky-sport-bundesliga-3-de.png",  # Sky Sport Bundesliga 3 HD
	"297": LOGO_BASE + "sky-sport-bundesliga-4-de.png",  # Sky Sport Bundesliga 4 HD
	"307": LOGO_BASE + "sky-sport-bundesliga-5-de.png",  # Sky Sport Bundesliga 5 HD
	"317": LOGO_BASE + "sky-sport-bundesliga-6-de.png",  # Sky Sport Bundesliga 6 HD
	"327": LOGO_BASE + "sky-sport-bundesliga-7-de.png",  # Sky Sport Bundesliga 7 HD
	"337": LOGO_BASE + "sky-sport-bundesliga-8-de.png",  # Sky Sport Bundesliga 8 HD
	"257": LOGO_BASE + "sky-sport-bundesliga-9-de.png",  # Sky Sport Bundesliga 9 HD
	"105": LOGO_BASE + "sky-sport-bundesliga-de.png",  # Sky Sport Bundesliga HD
	"552": LOGO_BASE + "sky-sport-bundesliga-de.png",  # Sky Sport Bundesliga UHD
	"17": LOGO_BASE + "sky-sport-f1-de.png",  # Sky Sport F1 HD
	"144": LOGO_BASE + "sky-sport-golf-de.png",  # Sky Sport Golf HD
	"141": LOGO_BASE + "sky-sport-mix-de.png",  # Sky Sport Mix HD
	"108": LOGO_BASE + "sky-sport-news-de.png",  # Sky Sport News HD
	"145": LOGO_BASE + "sky-sport-premier-league-de.png",  # Sky Sport Premier League HD
	"114": LOGO_BASE + "sky-sport-tennis-de.png",  # Sky Sport Tennis HD
	"129": LOGO_BASE + "sky-sport-top-event-de.png",  # Sky Sport Top Event HD
	"553": LOGO_BASE + "sky-sport-de.png",  # Sky Sport UHD
	"32": LOGO_BASE + "sonnenklar-tv-de.png",  # Sonnenklar TV
	"5400": LOGO_BASE + "sonnenklar-tv-de.png",  # sonnenklar.TV HD
	"690": LOGO_BASE + "sr-fernsehen-de.png",  # SR Fernsehen HD
	"3404": LOGO_BASE + "stimmungs-garten-tv-de.png",  # Stimmungsgarten TV
	"637": LOGO_BASE + "swr-bw-de.png",  # SWR BW HD
	"5421": LOGO_BASE + "tele-5-de.png",  # TELE 5 HD Austria
	"71": LOGO_BASE + "tlc-austria-at.png",  # TLC Austria
	"5804": LOGO_BASE + "tv-ingolstadt-de.png",  # tv.ingolstadt HD
	"3018": LOGO_BASE + "volksmusik-tv-de.png",  # Volksmusik.TV
	"8805": LOGO_BASE + "vox-de.png",  # VOX Austria
	"1921": LOGO_BASE + "vox-de.png",  # VOX HD Austria
	"8333": LOGO_BASE + "wdr-aachen-de.png",  # WDR HD Aachen
	"8334": LOGO_BASE + "wdr-bielefeld-de.png",  # WDR HD Bielefeld
	"8335": LOGO_BASE + "wdr-bonn-de.png",  # WDR HD Bonn
	"8336": LOGO_BASE + "wdr-dortmund-de.png",  # WDR HD Dortmund
	"8337": LOGO_BASE + "wdr-duisburg-de.png",  # WDR HD Duisburg
	"8339": LOGO_BASE + "wdr-essen-de.png",  # WDR HD Essen
	"8341": LOGO_BASE + "wdr-siegen-de.png",  # WDR HD Siegen
	"8342": LOGO_BASE + "wdr-wuppertal-de.png",  # WDR HD Wuppertal
	"1118": LOGO_BASE + "welt-de.png",  # WELT HD AT
	"2002": LOGO_BASE + "xplore-de.png",  # XPLORE
	"2012": LOGO_BASE + "xplore-de.png",  # XPLORE HD
	# --- ergänzt aus TV Spielfilm / TV Digital / Magenta ---
	"5031": LOGO_BASE + "magenta_2233e3045360c380c947a5f8b7982810e9bfa943.png",  # Al Jazeera English HD [magenta]
	"630": LOGO_BASE + "magenta_693dd457dbe93d68705a05c3fb6069178a314d41.png",  # BR Fernsehen Nord HD [magenta]
	"631": LOGO_BASE + "magenta_203c9e34b509b9a484eea386db01f28eb676e396.png",  # BR Fernsehen Süd HD [magenta]
	"1793": TVS_BASE + "DISNE.png",  # Disney TV [tvsp]
	"5500": TVS_BASE + "DISNE.png",  # Disney TV HD [tvsp]
	"5510": TVS_BASE + "DISNE.png",  # Disney TV HD Austria [tvsp]
	"650": LOGO_BASE + "magenta_a4ce303342164a3355661c9b4013085c700012ef.png",  # hr-fernsehen HD [magenta]
	"5403": LOGO_BASE + "magenta_f026275c547d85e4e0b09a44a66bf0d1f4ab12fa.png",  # Juwelo HD [magenta]
	"787": LOGO_BASE + "kabel1.png",  # Kabel 1 Austria [own]
	"1325": LOGO_BASE + "epg_12198.png",  # Kabel 1 Doku HD Austria [tvd]
	"5312": LOGO_BASE + "epg_12198.png",  # kabel1 Doku austria [tvd]
	"3113": LOGO_BASE + "magenta_3fa3bef4ba5fdf86b00da59bef918f3a7f94557b.png",  # L-TV [magenta]
	"5801": TVS_BASE + "TVM.png",  # münchen.tv HD [tvsp]
	"130": TVS_BASE + "N-GHD.png",  # NatGeo HD [tvsp]
	"8680": LOGO_BASE + "magenta_7d7ef98c5806c082423a0127158b35e7a1e2996a.png",  # NICK / Comedy Central+1 [magenta]
	"3314": TVS_BASE + "OE24TV.png",  # oe24.TV HD [tvsp]
	"3308": TVS_BASE + "ORF3.png",  # ORF III HD [tvsp]
	"3309": LOGO_BASE + "epg_759.png",  # ORF SPORT+ HD [tvd]
	"5311": LOGO_BASE + "pro7maxx.png",  # Pro7 MAXX Austria [own]
	"1324": LOGO_BASE + "pro7maxx.png",  # Pro7 MAXX HD Austria [own]
	"2006": LOGO_BASE + "magenta_2ea855c25865578dcb4e07c95a941e0c8eacd419.png",  # RTL Bayern [magenta]
	"5310": LOGO_BASE + "epg_12193.png",  # SAT.1 Gold Österreich [tvd]
	"407": LOGO_BASE + "skycinemaaction.png",  # Sky Cinema Action HD +24 [own]
	"330": LOGO_BASE + "epg_12195.png",  # Sky Cinema Blockbuster HD [tvd]
	"332": LOGO_BASE + "epg_12195.png",  # Sky Cinema Blockbuster HD +24 [tvd]
	"409": LOGO_BASE + "skycinemaclassics.png",  # Sky Cinema Classics HD +24 [own]
	"333": LOGO_BASE + "sky-cinema-feel-good-uk.png",  # Sky Cinema Feelgood HD +24 [own]
	"400": LOGO_BASE + "skycinemapremieren.png",  # Sky Cinema Premiere HD +24 [own]
	"104": LOGO_BASE + "epg_12201.png",  # Sky Sport NFL HD [tvd]
	"8815": LOGO_BASE + "superrtl.png",  # SUPER RTL A [own]
	"6915": LOGO_BASE + "magenta_030bc6aa03333b5b7619edc4e6cc2a4b4bfa0289.png",  # TV5MONDE EUROPE HD [magenta]
	# --- ergänzt aus simpliTV (AT) ---
	"619": LOGO_BASE + "simpli_bloomberg-television-sw.png",  # Bloomberg Europe TV [simpliTV]
	"3227": LOGO_BASE + "simpli_hopetv-hd-white-small.png",  # Hope TV [simpliTV]
	"651": LOGO_BASE + "simpli_mdr-weiss-kopie.png",  # MDR Sachsen HD [simpliTV]
	"3303": LOGO_BASE + "simpli_icons-wei/orf-hd-burgenland-wei-f-white.png",  # ORF2B HD [simpliTV]
	"3302": LOGO_BASE + "simpli_icons-wei/orf-hd-ka-ernten-wei-f-white.png",  # ORF2K HD [simpliTV]
	"4916": LOGO_BASE + "simpli_icons-wei/orf-no-e-hd-wei-f-white.png",  # ORF2N HD [simpliTV]
	"3304": LOGO_BASE + "simpli_icons-wei/orf-oo-e-hd-wei-f-white.png",  # ORF2O HD [simpliTV]
	"3305": LOGO_BASE + "simpli_icons-wei/orf-salzburg-hd-wei-f-white.png",  # ORF2S HD [simpliTV]
	"3301": LOGO_BASE + "simpli_icons-wei/orf-steiermark-hd-wei-f-white.png",  # ORF2St HD [simpliTV]
	"3306": LOGO_BASE + "simpli_icons-wei/orf-tirol-hd-wei-f-white.png",  # ORF2T HD [simpliTV]
	"3307": LOGO_BASE + "simpli_icons-wei/orf-vorarlberg-hd-wei-f-white.png",  # ORF2V HD [simpliTV]
	"4912": LOGO_BASE + "simpli_orf-w-weiss-kopie.png",  # ORF2W HD [simpliTV]
	"8332": LOGO_BASE + "simpli_wdr-fernsehen-hd-sw.png",  # WDR HD Köln [simpliTV]
}
# ==========================================================

import argparse
import gzip
import sys
import time
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

import requests

BASE = "https://atlantis.epgsky.com"
IMAGE_BASE = "https://de.imageservice.sky.com/pd-image"

# Sky-Hauptgenre (Feld "eg") -> XMLTV-Kategorie. Empirisch ermittelt, bei Bedarf
# anpassen. Codes ohne Eintrag erzeugen keine Kategorie.
GENRES = {
	0: "Kinder",
	1: "Spielfilm & Serie",
	2: "Dokumentation",
	3: "Show & Unterhaltung",
	4: "Sport",
	5: "Kinder",
	6: "Musik",
	7: "Musik",
	8: "Dokumentation",
	9: "Dokumentation",
	10: "Kinder",
}
HEADERS = {
	"x-skyott-provider": "SKY",
	"x-skyott-proposition": "SKYQ",
	"x-skyott-territory": TERRITORY,
	"x-skyott-device": "MOBILE",
	"x-skyott-platform": "ANDROID",
	"User-Agent": "okhttp/4.12.0",
}


def get_json(url, attempts=4, timeout=30):
	"""GET mit JSON und einfachem Backoff (2s, 4s, 8s) bei 5xx/Netzfehlern."""
	error = None
	for attempt in range(attempts):
		try:
			r = requests.get(url, headers=HEADERS, timeout=timeout)
			r.raise_for_status()
			return r.json()
		except (requests.RequestException, ValueError) as exc:
			error = exc
			status = getattr(getattr(exc, "response", None), "status_code", None)
			if status is not None and 400 <= status < 500 and status != 429:
				break
			if attempt + 1 < attempts:
				time.sleep(2 ** (attempt + 1))
	raise RuntimeError("Abruf fehlgeschlagen fuer %s: %s" % (url, error))


def fetch_services():
	"""Komplette Senderliste der Region: {sid: {"name":..., "num":...}}."""
	data = get_json(f"{BASE}/as/services/{BOUQUET}/{SUBBOUQUET}")
	out = {}
	for s in data.get("services", []):
		out[str(s.get("sid"))] = {"name": s.get("t") or s.get("sid"), "num": s.get("c") or ""}
	return out


def fetch_schedule(sid, day):
	"""Sendungen eines Senders an einem Tag (datetime, UTC-Datum)."""
	url = f"{BASE}/as/schedule/{day.strftime('%Y%m%d')}/{sid}"
	try:
		data = get_json(url)
	except RuntimeError:
		return []  # einzelner Tag/Sender darf fehlen, ohne alles abzubrechen
	events = []
	for block in data.get("schedule", []):
		events.extend(block.get("events", []))
	return events


def xmltv_time(unix_seconds):
	return datetime.fromtimestamp(int(unix_seconds), timezone.utc).strftime("%Y%m%d%H%M%S")


def build(ids, days):
	services = fetch_services()
	now = datetime.now(timezone.utc)
	day_list = [now + timedelta(days=i) for i in range(days)]

	lines = ['<?xml version="1.0" encoding="UTF-8" ?>\n<!DOCTYPE tv SYSTEM "xmltv.dtd">\n']
	lines.append('<tv generator-info-name="sky_guide.py" source-info-name="atlantis.epgsky.com">\n')

	# Senderliste
	for sid in ids:
		info = services.get(str(sid), {"name": str(sid), "num": ""})
		name = escape(str(info["name"]))
		lines.append(f'\t<channel id={quoteattr(str(sid))}>\n')
		lines.append(f'\t\t<display-name>{name}</display-name>\n')
		if info["num"]:
			lines.append(f'\t\t<display-name>{escape(str(info["num"]))}</display-name>\n')
		logo = LOGOS.get(str(sid))
		if logo:
			lines.append(f'\t\t<icon src={quoteattr(str(logo))} />\n')
		lines.append('\t</channel>\n')

	# Programme je Sender/Tag, dedupliziert nach Startzeit
	total = 0
	for sid in ids:
		seen = set()
		events = []
		for day in day_list:
			for e in fetch_schedule(sid, day):
				st = e.get("st")
				if st is None or st in seen:
					continue
				seen.add(st)
				events.append(e)
		events.sort(key=lambda e: e["st"])
		name = services.get(str(sid), {}).get("name", sid)
		for e in events:
			total += 1
			start = xmltv_time(e["st"])
			stop = xmltv_time(int(e["st"]) + int(e.get("d", 0)))
			lines.append(f'\t<programme start="{start} +0000" stop="{stop} +0000" channel={quoteattr(str(sid))}>\n')
			title = escape(str(e.get("t") or ""))
			lines.append(f'\t\t<title lang="de">{title}</title>\n')
			sy = e.get("sy")
			if sy:
				lines.append(f'\t\t<desc lang="de">{escape(str(sy))}</desc>\n')
			season = e.get("seasonnumber")
			episode = e.get("episodenumber")
			if season or episode:
				s = f"S{season}" if season else ""
				ep = f"E{episode}" if episode else ""
				lines.append(f'\t\t<episode-num system="onscreen">{escape((s + " " + ep).strip())}</episode-num>\n')
			genre = GENRES.get(e.get("eg"))
			if genre:
				lines.append(f'\t\t<category lang="de">{escape(genre)}</category>\n')
			if INCLUDE_IMAGES and e.get("programmeuuid"):
				img = f'{IMAGE_BASE}/{e["programmeuuid"]}/cover/{IMAGE_WIDTH}'
				lines.append(f'\t\t<icon src={quoteattr(img)} />\n')
			rating = e.get("r")
			if rating:
				lines.append(f'\t\t<rating>\n\t\t\t<value>{escape(str(rating))}</value>\n\t\t</rating>\n')
			if e.get("et"):
				lines.append(f'\t\t<category lang="en">{escape(str(e["et"]))}</category>\n')
			lines.append('\t</programme>\n')
		print(f"  {sid} ({name}): {len(events)} Sendungen", file=sys.stderr)
	lines.append('</tv>\n')
	print(f"Gesamt: {total} Sendungen, {len(ids)} Sender", file=sys.stderr)
	return "".join(lines)


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("--list", action="store_true", help="Alle Sender (sid, Nr, Name) anzeigen und beenden")
	parser.add_argument("--days", type=int, default=DAYS)
	parser.add_argument("--output", default=OUTPUT)
	args = parser.parse_args()

	if args.list:
		services = fetch_services()
		for sid, info in sorted(services.items(), key=lambda kv: int(kv[1]["num"]) if str(kv[1]["num"]).isdigit() else 9999):
			print(f'{sid:>6}  Nr {str(info["num"]):>4}  {info["name"]}')
		return

	xml = build(IDS, args.days)
	# Vor dem Schreiben auf Gueltigkeit pruefen
	import xml.etree.ElementTree as ET
	ET.fromstring(xml)
	with open(args.output, "w", encoding="utf-8") as fh:
		fh.write(xml)
	with open(args.output, "rb") as src, gzip.open(args.output + ".gz", "wb") as dst:
		dst.writelines(src)
	print(f"Geschrieben: {args.output} (+ .gz)", file=sys.stderr)


if __name__ == "__main__":
	main()
