"""Body significance: how much a theatre matters to a campaign history on its own account, apart from what happens
there, hand-assigned to the theatres of the full solar-system layout and keyed by ``templateName``.

A stop-gap until several shares can contribute to one level: a kind lifts an event by the levels it declares for the
tier of the most significant theatre the event names. The table lists every theatre of the latest resist-long save,
which holds every theatre any sample save has. The reduced layouts are assumed to hold a subset of these, which no
sample has checked yet; a theatre missing from the table is ordinary and reported as an unknown. The tiers were drawn
up from each theatre's hab sites (its moons' included) and its strategic place. Eris is no body of the full layout.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class BodySignificance(StrEnum):
    """The tiers, least significant first."""

    ORDINARY = "ordinary"
    """The small asteroids, centaurs, comets and Kuiper belt objects, and the Sun–planet L3, L4 and L5 points."""
    NOTABLE = "notable"
    """The inner planets with their moons and the largest bodies of the main belt."""
    FRONTIER = "frontier"
    """The giant planets with their moon systems and the largest, richest dwarf planets beyond them: where humanity
    pushes out past the main belt."""


_BY_TIER: dict[BodySignificance, tuple[str, ...]] = {
    BodySignificance.FRONTIER: (
        "Jupiter",
        "Saturn",
        "Uranus",
        "Neptune",
        "Pluto",
        "Haumea",
        "Makemake",
    ),
    BodySignificance.NOTABLE: (
        "Mercury",
        "Venus",
        "Earth",
        "Mars",
        "Ceres",
        "2Pallas",
        "4Vesta",
        "10Hygiea",
        "16Psyche",
    ),
    BodySignificance.ORDINARY: (
        "3Juno",
        "5Astraea",
        "6Hebe",
        "7Iris",
        "8Flora",
        "9Metis",
        "11Parthenope",
        "12Victoria",
        "13Egeria",
        "14Irene",
        "15Eunomia",
        "17Thetis",
        "18Melpomene",
        "19Fortuna",
        "20Massalia",
        "21Lutetia",
        "22Kalliope",
        "23Thalia",
        "24Themis",
        "25Phocaea",
        "26Proserpina",
        "27Euterpe",
        "28Bellona",
        "29Amphitrite",
        "30Urania",
        "31Euphrosyne",
        "34Circe",
        "35Leukothea",
        "36Atalante",
        "37Fides",
        "38Leda",
        "39Laetitia",
        "40Harmonia",
        "41Daphne",
        "42Isis",
        "43Ariadne",
        "44Nysa",
        "45Eugenia",
        "46Hestia",
        "47Aglaja",
        "48Doris",
        "49Pales",
        "51Nemausa",
        "52Europa",
        "54Alexandra",
        "55Pandora",
        "56Melete",
        "57Mnemosyne",
        "59Elpis",
        "62Erato",
        "63Ausonia",
        "65Cybele",
        "68Leto",
        "69Hesperia",
        "76Freia",
        "85Io",
        "87Sylvia",
        "88Thisbe",
        "89Julia",
        "92Undina",
        "93Minerva",
        "94Aurora",
        "95Arethusa",
        "96Aegle",
        "97Klotho",
        "104Klymene",
        "106Dione",
        "107Camilla",
        "110Lydia",
        "114Kassandra",
        "117Lomia",
        "120Lachesis",
        "121Hermione",
        "127Johanna",
        "128Nemesis",
        "129Antigone",
        "130Elektra",
        "132Aethra",
        "135Hertha",
        "137Meliboea",
        "139Juewa",
        "146Lucina",
        "153Hilda",
        "154Bertha",
        "165Loreley",
        "168Sibylla",
        "185Eunike",
        "187Lamberta",
        "190Ismene",
        "192Nausikaa",
        "194Prokne",
        "196Philomela",
        "209Dido",
        "216Kleopatra",
        "221Eos",
        "230Athamantis",
        "233Asterope",
        "238Hypatia",
        "241Germania",
        "246Asperina",  # 246 Asporina
        "250Bettina",
        "253Mathilde",
        "259Aletheia",
        "279Thule",
        "308Polyxo",
        "323Brucia",
        "324Bamberga",
        "325Heidelberga",
        "328Gudrun",
        "334Chicago",
        "336Lacadiera",
        "349Dembowska",
        "354Eleonora",
        "356Liguria",
        "361Bononia",
        "372Palma",
        "375Ursula",
        "386Siegena",
        "391Ingeborg",
        "409Aspasia",
        "419Aurelia",
        "423Diotima",
        "433Eros",
        "434Hungaria",
        "444Gyptis",
        "451Patientia",
        "475Ocllo",
        "488Kreusa",
        "490Veritas",
        "511Davida",
        "512Taurinensis",
        "532Herculina",
        "536Merapi",
        "566Stereoskopia",
        "588Achilles",
        "596Scheila",
        "617Patroclus",
        "624Hektor",
        "654Zelinda",
        "699Hela",
        "702Alauda",
        "704Interamnia",
        "747Winchester",
        "762Pulcova",
        "776Berbericia",
        "790Praetoria",
        "911Agamemnon",
        "944Hidalgo",
        "1036Ganymed",
        "1143Odysseus",
        "1172Aneas",  # 1172 Äneas
        "1173Anchises",
        "1437Diomedes",
        "1627Ivar",
        "1866Sisyphus",
        "1867Deiphobus",
        "1911Schubart",
        "1951Lick",
        "2060Chiron",
        "2064Thomsen",
        "2204Lyyli",
        "2212Hephaistos",
        "3200Phaethon",
        "3317Paris",
        "3353Jarvis",
        "3451Mentor",
        "3552DonQuixote",
        "3753Cruithne",
        "4954Eric",
        "5145Pholus",
        "5731Zeus",
        "7066Nessus",
        "7092Cadmus",
        "8405Asbolus",
        "10199Chariklo",
        "15789KBO",  # 15789 Anguta
        "19521Chaos",  # Chaos
        "20000Varuna",  # Varuna
        "28978Ixion",  # Ixion
        "31824Elatus",
        "32532Thereus",
        "49036Pelion",
        "Quaoar",
        "52762Asteroid",  # 52762 Khonsu
        "52872Okyrhoe",
        "52975Cyllarus",
        "53319Asteroid",  # 53319 Thoth
        "54598Bienor",
        "55565KBO",  # Aya
        "55576Amycus",
        "55637KBO",  # Ranginui
        "60558Echeclus",
        "78799KBO",  # Xewioso
        "83982Crantor",
        "84922KBO",  # 84922 Veles
        "90482Orcus",  # Orcus
        "90568KBO",  # Goibniu
        "95626Centaur",  # 95626 Demeleon
        "120061Centaur",  # 120061 Lykas
        "Salacia",
        "120348KBO",  # 120348 Xolas
        "136204Centaur",  # 136204 Rhaecus
        "145452KBO",  # Ritona
        "174567Varda",  # Varda
        "202421KBO",  # Unkulunkulu
        "208996KBO",  # Achlys
        "278361KBO",  # Marduk
        "281371Centaur",  # 281371 Pyretos
        "307261KBO",  # Máni
        "315898Centaur",  # 315898 Latreus
        "342842Centaur",  # 342842 Lykidas
        "440030KBO",  # Kuterastan
        "447178Centaur",  # 447178 Agrius
        "455502KBO",  # Luison
        "470308KBO",  # Volturnus
        "470443KBO",  # Tagaloa
        "472271KBO",  # Katonda
        "472651Centaur",  # 472651 Dryalos
        "482824KBO",  # Agudar
        "523645KBO",  # Mbombo
        "523681KBO",  # Coatlicue
        "523727Centaur",  # 523727 Eurytion
        "523750KBO",  # Anansi
        "559182KBO",  # Enki
        "562274Centaur",  # 562274 Hippasus
        "612243Centaur",  # 612243 Penthesilea
        "612533KBO",  # Chernobog
        "613490Centaur",  # 613490 Myrina
        "636872Centaur",  # 636872 Caeneus
        "2008LC18Centaur",  # 2008 LC18 Aegea
        "2010FX86KBO",  # Olorun
        "2010KZ39KBO",  # Izanagi
        "2010THCentaur",  # 2010 TH Antimakhos
        "2011GN27Centaur",  # 2011 GN27 Dictys
        "2011HM102Centaur",  # 2011 HM102 Myrleia
        "2011MM4Centaur",  # 2011 MM4 Bromos
        "2011QF99Centaur",  # 2011 QF99 Exadius
        "2013KY18Centaur",  # 2013 KY18 Ephesos
        "2014WP50KBO",  # Huracan
        "2014YA50KBO",  # Nareau
        "2017OF69KBO",  # Meng Po
        "SwiftTuttle",  # Comet Swift-Tuttle
        "Neujmin",  # Comet Neujmin 1
        "Loneos",  # Comet Loneos
        "Levy",  # Comet Levy 1
        "Halley",  # Halley's Comet
        "Tempel",  # Comet Tempel 2
        "PonsBrooks",  # Comet Pons-Brooks
        "ArendRigaux",  # Comet Arend-Rigaux
        "Machholz",  # Comet Machholz 1
        "Encke",  # Comet Encke
        # The Sun–planet points that lie away from their planet are theatres of their own (ADR-0034).
        "SunMercuryL3",  # Sun-Mercury L3
        "SunMercuryL4",  # Sun-Mercury L4
        "SunMercuryL5",  # Sun-Mercury L5
        "SunVenusL3",  # Sun-Venus L3
        "SunVenusL4",  # Sun-Venus L4
        "SunVenusL5",  # Sun-Venus L5
        "SunEarthL3",  # Sun-Earth L3
        "SunEarthL4",  # Sun-Earth L4
        "SunEarthL5",  # Sun-Earth L5
        "SunMarsL3",  # Sun-Mars L3
        "SunMarsL4",  # Sun-Mars L4
        "SunMarsL5",  # Sun-Mars L5
        "SunJupiterL3",  # Sun-Jupiter L3
        "SunJupiterL4",  # Sun-Jupiter L4
        "SunJupiterL5",  # Sun-Jupiter L5
        "SunSaturnL3",  # Sun-Saturn L3
        "SunSaturnL4",  # Sun-Saturn L4
        "SunSaturnL5",  # Sun-Saturn L5
        "SunUranusL3",  # Sun-Uranus L3
        "SunUranusL4",  # Sun-Uranus L4
        "SunUranusL5",  # Sun-Uranus L5
        "SunNeptuneL3",  # Sun-Neptune L3
        "SunNeptuneL4",  # Sun-Neptune L4
        "SunNeptuneL5",  # Sun-Neptune L5
    ),
}

BODY_SIGNIFICANCE: Mapping[str, BodySignificance] = MappingProxyType(
    {name: tier for tier, names in _BY_TIER.items() for name in names}
)
"""Each theatre's tier by the ``templateName`` of its anchor: a body orbiting the Sun, or a Sun–planet L3, L4 or L5
point."""
