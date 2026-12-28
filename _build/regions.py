# German state (Bundesland) for each company city on the board, for JobPosting addressRegion.
# Ambiguous town names were resolved via the company's postcode (e.g. Neunkirchen 57290 = NRW, Friedberg 86316 = Bayern).
_BY = 'Bayern'; _BW = 'Baden-Württemberg'; _NW = 'Nordrhein-Westfalen'; _NI = 'Niedersachsen'; _HE = 'Hessen'
_RP = 'Rheinland-Pfalz'; _SH = 'Schleswig-Holstein'; _SL = 'Saarland'; _TH = 'Thüringen'; _SN = 'Sachsen'
_ST = 'Sachsen-Anhalt'; _BB = 'Brandenburg'; _MV = 'Mecklenburg-Vorpommern'
REGION = {
 'Berlin': 'Berlin', 'Hamburg': 'Hamburg', 'Bremen': 'Bremen', 'Bremerhaven': 'Bremen',
 'Aachen': _NW, 'Arnsberg': _NW, 'Bergkamen': _NW, 'Bochum': _NW, 'Bonn': _NW, 'Düsseldorf': _NW, 'Essen': _NW,
 'Gelsenkirchen': _NW, 'Hüllhorst': _NW, 'Köln': _NW, 'Krefeld': _NW, 'Meckenheim': _NW, 'Mülheim an der Ruhr': _NW,
 'Münster': _NW, 'Neunkirchen': _NW, 'Siegen': _NW, 'Solingen': _NW, 'Steinhagen': _NW, 'Troisdorf': _NW, 'Windeck': _NW,
 'Augsburg': _BY, 'Bad Steben': _BY, 'Baierbrunn': _BY, 'Freising': _BY, 'Friedberg': _BY, 'Gaimersheim': _BY,
 'Grünwald': _BY, 'Herzogenaurach': _BY, 'Immenstadt i. Allgäu': _BY, 'Ingolstadt': _BY, 'Ismaning': _BY,
 'Maxhütte-Haidhof': _BY, 'München': _BY, 'Nürnberg': _BY, 'Oberhaching': _BY, 'Planegg': _BY, 'Pressath': _BY,
 'Pullach i. Isartal': _BY, 'Rottendorf': _BY, 'Schlüsselfeld': _BY, 'Starnberg': _BY, 'Wendelstein': _BY, 'Würzburg': _BY,
 'Bad Friedrichshall': _BW, 'Freiburg im Breisgau': _BW, 'Heidelberg': _BW, 'Heidenheim an der Brenz': _BW,
 'Heilbronn': _BW, 'Karlsruhe': _BW, 'Mannheim': _BW, 'Metzingen': _BW, 'Offenburg': _BW, 'Rust': _BW,
 'Schwäbisch Hall': _BW, 'Stuttgart': _BW, 'Ulm': _BW, 'Walldorf': _BW,
 'Bad Nauheim': _HE, 'Frankfurt am Main': _HE, 'Fulda': _HE, 'Kassel': _HE, 'Obertshausen': _HE,
 'Braunschweig': _NI, 'Burgwedel': _NI, 'Emmerthal': _NI, 'Hannover': _NI, 'Oldenburg': _NI, 'Soltau': _NI, 'Wolfsburg': _NI,
 'Höhr-Grenzhausen': _RP, 'Koblenz': _RP, 'Trier': _RP,
 'Büdelsdorf': _SH, 'Kiel': _SH, 'Schönkirchen': _SH,
 'Völklingen': _SL, 'Erfurt': _TH, 'Jena': _TH, 'Leipzig': _SN, 'Magdeburg': _ST, 'Schönefeld': _BB,
 # job locations from the feeds (not company cities), for /job/ pages
 'Dortmund': _NW, 'Mönchengladbach': _NW, 'Neuss': _NW, 'Regensburg': _BY, 'Esslingen am Neckar': _BW, 'Gaildorf': _BW,
 'Konstanz': _BW, 'Mainz': _RP, 'Dresden': _SN, 'Chemnitz': _SN, 'Teltow': _BB,
 # more job locations from the feeds (unambiguous town names only; ambiguous ones such as Halle, Bornheim or
 # Neuenstein stay out and get no addressRegion)
 'Bielefeld': _NW, 'Bottrop': _NW, 'Duisburg': _NW, 'Hamm': _NW, 'Kreuztal': _NW, 'Langenfeld': _NW, 'Leverkusen': _NW,
 'Meerbusch': _NW, 'Oberhausen': _NW, 'Paderborn': _NW, 'Recklinghausen': _NW, 'Wuppertal': _NW,
 'Erlangen': _BY, 'Fürth': _BY, 'Passau': _BY, 'Neufahrn bei Freising': _BY, 'Asperg': _BW, 'Ludwigsburg': _BW,
 'Darmstadt': _HE, 'Gießen': _HE, 'Hanau': _HE, 'Offenbach am Main': _HE, 'Wetzlar': _HE, 'Wiesbaden': _HE,
 'Emden': _NI, 'Göttingen': _NI, 'Langenhagen': _NI, 'Wilhelmshaven': _NI, 'Bad Segeberg': _SH, 'Neumünster': _SH,
 'Rendsburg': _SH, 'Saarbrücken': _SL, 'Cottbus': _BB, 'Potsdam': _BB, 'Rostock': _MV,
 # towns named in job titles or feeds (29 Sep); a place name shared only with a small village elsewhere counts as unambiguous
 'Castrop-Rauxel': _NW, 'Greven': _NW, 'Hürth': _NW, 'Lüdenscheid': _NW, 'Garmisch-Partenkirchen': _BY,
 'Böblingen': _BW, 'Bad Säckingen': _BW, 'Lörrach': _BW, 'Pforzheim': _BW, 'Reutlingen': _BW, 'Tübingen': _BW,
 'Limburg an der Lahn': _HE, 'Frankenthal (Pfalz)': _RP, 'Osnabrück': _NI, 'Ahrensburg': _SH, 'Börnsen': _SH,
 'Lübeck': _SH, 'Mölln': _SH, 'Norderstedt': _SH, 'Reinbek': _SH, 'Sylt': _SH, 'Dallgow-Döberitz': _BB, 'Schwerin': _MV,
 # Zalando offices (5 Oct)
 'Ansbach': _BY, 'Lahr': _BW, 'Ludwigsfelde': _BB,
 # towns named in job titles (Targobank, Modepark, LVM, TUI, ERGO; 11 Oct)
 'Bensheim': _HE, 'Aschaffenburg': _BY, 'Verden': _NI, 'Lüneburg': _NI, 'Cuxhaven': _NI, 'Dinslaken': _NW, 'Bocholt': _NW,
 'Bünde': _NW, 'Detmold': _NW, 'Grevenbroich': _NW, 'Düren': _NW, 'Alsdorf': _NW, 'Hückelhoven': _NW, 'Moers': _NW,
 'Backnang': _BW, 'Villingen-Schwenningen': _BW, 'Hockenheim': _BW, 'Schwäbisch Gmünd': _BW, 'Idar-Oberstein': _RP,
 'Bautzen': _SN, 'Mühldorf am Inn': _BY, 'Weinheim': _BW, 'Wiesloch': _BW, 'Speyer': _RP, 'Worms': _RP,
 'Ludwigshafen am Rhein': _RP, 'Siegburg': _NW, 'Bergheim': _NW, 'Itzehoe': _SH, 'Elmshorn': _SH, 'Greifswald': _MV,
 'Ahlen': _NW, 'Ahaus': _NW, 'Legden': _NW, 'Horstmar': _NW, 'Oelde': _NW, 'Nottuln': _NW, 'Laer': _NW, 'Bramsche': _NI,
 'Wallenhorst': _NI, 'Twistringen': _NI, 'Lübben': _BB, 'Rottach-Egern': _BY, 'Emmelshausen': _RP,
 # BMW plant named in the job card (18 Oct)
 'Dingolfing': _BY,
 # company cities that were missing (7 Dec; state checked against each company's postcode): their jobs had no addressRegion
 # and were left out of the {{state:…}} counts (Bosch, TeamViewer, OBI, ZOXS, WEB.DE, Thalia, Würth, Miele, …)
 'Gerlingen': _BW, 'Göppingen': _BW, 'Künzelsau': _BW, 'Michelfeld': _BW, 'Wermelskirchen': _NW, 'Wesel': _NW,
 'Hagen': _NW, 'Gütersloh': _NW, 'Telgte': _NW, 'Montabaur': _RP, 'Dägeling': _SH, 'Lutherstadt Wittenberg': _ST,
 'Nortmoor': _NI,
 # job locations on /job/ pages without addressRegion (28 Dec): Wolters Kluwer (Garching, Ravensburg), Bundesliga Media
 # (Unterföhring). Both German Garchings (bei München, an der Alz) are in Bayern. Halle stays out (Flaconi's is Halle (Saale), but
 # the feed only says "Halle", and Halle (Westf.) is in NRW).
 'Garching': _BY, 'Unterföhring': _BY, 'Ravensburg': _BW,
}
