"""Colonisation regions keyed by the template of the system's solar-orbiting body."""

from __future__ import annotations

_REGIONS = {
    "Mercury system": ["Mercury"],
    "Venus system": ["Venus"],
    "Earth system": ["Earth"],
    "Mars system": ["Mars"],
    "Jupiter system": ["Jupiter"],
    "Saturn system": ["Saturn"],
    "Uranus system": ["Uranus"],
    "Neptune system": ["Neptune"],
    "Main asteroid belt": """
        Ceres 2Pallas 3Juno 4Vesta 5Astraea 6Hebe 7Iris 8Flora 9Metis 10Hygiea 11Parthenope 12Victoria 13Egeria
        14Irene 15Eunomia 16Psyche 17Thetis 18Melpomene 19Fortuna 20Massalia 21Lutetia 22Kalliope 23Thalia
        24Themis 25Phocaea 26Proserpina 27Euterpe 28Bellona 29Amphitrite 30Urania 31Euphrosyne 34Circe
        35Leukothea 36Atalante 37Fides 38Leda 39Laetitia 40Harmonia 41Daphne 42Isis 43Ariadne 44Nysa 45Eugenia
        46Hestia 47Aglaja 48Doris 49Pales 51Nemausa 52Europa 54Alexandra 55Pandora 56Melete 57Mnemosyne 59Elpis
        62Erato 63Ausonia 65Cybele 68Leto 69Hesperia 76Freia 85Io 87Sylvia 88Thisbe 89Julia 92Undina 93Minerva
        94Aurora 95Arethusa 96Aegle 97Klotho 104Klymene 106Dione 107Camilla 110Lydia 114Kassandra 117Lomia
        120Lachesis 121Hermione 127Johanna 128Nemesis 129Antigone 130Elektra 135Hertha 137Meliboea 139Juewa
        146Lucina 154Bertha 165Loreley 168Sibylla 185Eunike 187Lamberta 192Nausikaa 194Prokne 196Philomela
        209Dido 216Kleopatra 221Eos 230Athamantis 233Asterope 238Hypatia 241Germania 246Asperina 250Bettina
        253Mathilde 259Aletheia 308Polyxo 324Bamberga 325Heidelberga 328Gudrun 336Lacadiera 349Dembowska
        354Eleonora 356Liguria 372Palma 375Ursula 386Siegena 409Aspasia 419Aurelia 423Diotima 444Gyptis
        451Patientia 488Kreusa 490Veritas 511Davida 532Herculina 536Merapi 566Stereoskopia 596Scheila 654Zelinda
        702Alauda 704Interamnia 747Winchester 762Pulcova 776Berbericia 790Praetoria
    """.split(),
    "Mars crossers": """
        132Aethra 323Brucia 391Ingeborg 475Ocllo 512Taurinensis 699Hela 1951Lick 2064Thomsen 2204Lyyli
    """.split(),
    "Hilda group": """
        153Hilda 190Ismene 334Chicago 361Bononia 1911Schubart
    """.split(),
    "Thule group": """
        279Thule
    """.split(),
    "Near-Earth asteroids": """
        433Eros 1036Ganymed 1627Ivar 1866Sisyphus 2212Hephaistos 3200Phaethon 3552DonQuixote 3753Cruithne
        4954Eric 5731Zeus 7092Cadmus 52762Asteroid 53319Asteroid
    """.split(),
    "Hungaria group": """
        434Hungaria 3353Jarvis
    """.split(),
    "Jupiter Trojans": """
        588Achilles 617Patroclus 624Hektor 911Agamemnon 1143Odysseus 1172Aneas 1173Anchises 1437Diomedes
        1867Deiphobus 3317Paris 3451Mentor
    """.split(),
    "Centaurs": """
        944Hidalgo 2060Chiron 5145Pholus 7066Nessus 8405Asbolus 10199Chariklo 31824Elatus 32532Thereus
        49036Pelion 52872Okyrhoe 52975Cyllarus 54598Bienor 55576Amycus 60558Echeclus 83982Crantor 95626Centaur
        120061Centaur 136204Centaur 281371Centaur 315898Centaur 342842Centaur 447178Centaur 472651Centaur
        523727Centaur 562274Centaur 2010THCentaur 2011GN27Centaur 2011MM4Centaur
    """.split(),
    "Kuiper belt": """
        15789KBO 19521Chaos 20000Varuna 28978Ixion Quaoar 55565KBO 55637KBO 78799KBO 84922KBO 90482Orcus
        90568KBO Salacia 120348KBO Pluto Haumea Makemake 145452KBO 174567Varda 202421KBO 208996KBO 278361KBO
        307261KBO 440030KBO 455502KBO 470308KBO 470443KBO 472271KBO 482824KBO 523645KBO 523681KBO 523750KBO
        559182KBO 612533KBO 2010FX86KBO 2010KZ39KBO 2014WP50KBO 2014YA50KBO 2017OF69KBO
    """.split(),
    "Neptune Trojans": """
        612243Centaur 613490Centaur 2008LC18Centaur 2011HM102Centaur 2013KY18Centaur
    """.split(),
    "Uranus Trojans": """
        636872Centaur 2011QF99Centaur
    """.split(),
    "Comets": """
        SwiftTuttle Neujmin Loneos Levy Halley Tempel PonsBrooks ArendRigaux Machholz Encke
    """.split(),
}

REGION_BY_TEMPLATE = {template: region for region, templates in _REGIONS.items() for template in templates}
