"""Hand-assigned world areas of the region templates, keyed by ``templateName`` (ADR-0032)."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ..model.world_areas import WorldArea

# A region takes the area of the nation that holds it at game start, unless it lies on another continent from that
# nation's capital: an overseas region takes the area where it lies (marked below).
_BY_AREA: dict[WorldArea, tuple[str, ...]] = {
    WorldArea.EUROPE: (
        # Albania
        "2026_Tirana",
        # Austria
        "2026_Vienna",
        # Belgium-Luxembourg
        "2026_Belgium",
        # Bosnia-Herzegovina
        "2026_Sarajevo",
        # Bulgaria
        "2026_Bulgaria",
        # Croatia
        "2026_Zagreb",
        # Czechia
        "2026_Czechia",
        # Denmark
        "2026_Denmark",
        # Estonia
        "2026_Estonia",
        # Finland
        "2026_Finland",
        # France
        "2026_Lyon",
        "2026_Nantes",
        "2026_Paris",
        "2026_Toulouse",
        # Germany
        "2026_Bavaria",
        "2026_EastGermany",
        "2026_Germany",
        # Greece
        "2026_Greece",
        # Hungary
        "2026_Hungary",
        # Iceland
        "2026_Iceland",
        # Ireland
        "2026_Ireland",
        # Italy
        "2026_Italy",
        "2026_Milan",
        "2026_Naples",
        # Kosovo
        "2026_Kosovo",
        # Latvia
        "2026_Latvia",
        # Lithuania
        "2026_Lithuania",
        # Montenegro
        "2026_Montenegro",
        # Netherlands
        "2026_Netherlands",
        # North Macedonia
        "2026_NorthMacedonia",
        # Norway
        "2026_Norway",
        # Poland
        "2026_Gdansk",
        "2026_Katowice",
        "2026_Poland",
        # Portugal
        "2026_Azores",
        "2026_Portugal",
        # Romania
        "2026_Romania",
        "2026_Transylvania",
        # Serbia
        "2026_Belgrade",
        # Slovakia
        "2026_Slovakia",
        # Slovenia
        "2026_Slovenia",
        # Spain
        "2026_Barcelona",
        "2026_BasqueCountry",
        "2026_CanaryIslands",
        "2026_NorthernSpain",
        "2026_Spain",
        # Sweden
        "2026_Sweden",
        # Switzerland
        "2026_Zurich",
        # United Kingdom
        "2026_England",
        "2026_EnglishMidlands",
        "2026_NorthernIreland",
        "2026_Scotland",
        "2026_Wales",
    ),
    WorldArea.RUSSIA_CENTRAL_ASIA: (
        # Armenia
        "2026_Armenia",
        # Azerbaijan
        "2026_Azerbaijan",
        # Belarus
        "2026_Belarus",
        # Georgia
        "2026_Georgia",
        # Kazakhstan
        "2026_Almaty",
        "2026_Astana",
        # Kyrgyzstan
        "2026_Kyrgyzstan",
        # Moldova
        "2026_Moldova",
        # Mongolia
        "2026_Mongolia",
        # Russia
        "2026_Arkhangelsk",
        "2026_Crimea",
        "2026_EasternSiberia",
        "2026_Kaliningrad",
        "2026_Kamchatka",
        "2026_Karelia",
        "2026_Kirov",
        "2026_Makhachkala",
        "2026_Moskva",
        "2026_Norilsk",
        "2026_Novgorod",
        "2026_Rostovskaya",
        "2026_RussianFarEast",
        "2026_Sakha",
        "2026_SakhalinKurils",
        "2026_Surgut",
        "2026_Urals",
        "2026_Volga",
        "2026_Voronezh",
        "2026_WesternSiberia",
        # Tajikistan
        "2026_Tajikistan",
        # Turkmenistan
        "2026_Turkmenistan",
        # Ukraine
        "2026_Donetsk",
        "2026_Kharkiv",
        "2026_Kiev",
        "2026_Odesa",
        # Uzbekistan
        "2026_Karakalpakstan",
        "2026_Uzbekistan",
    ),
    WorldArea.MIDDLE_EAST: (
        # Iran
        "2026_Ahvaz",
        "2026_Isfahan",
        "2026_Mashhad",
        "2026_Tabriz",
        "2026_Tehran",
        # Iraq
        "2026_Baghdad",
        "2026_Mosul",
        # Israel
        "2026_Israel",
        # Jordan
        "2026_Jordan",
        # Kuwait
        "2026_Kuwait",
        # Lebanon
        "2026_Lebanon",
        # Oman
        "2026_Oman",
        # Palestine
        "2026_Palestine",
        # Qatar-Bahrain
        "2026_GulfStates",
        # Saudi Arabia
        "2026_Hijaz",
        "2026_Najd",
        "2026_Qassimah",
        # South Yemen
        "2026_Aden",
        # Syria
        "2026_Syria",
        # Türkiye
        "2026_Anatolia",
        "2026_Diyarbakir",
        "2026_Istanbul",
        # United Arab Emirates
        "2026_Dubai",
        # Yemen
        "2026_Yemen",
    ),
    WorldArea.AFRICA: (
        # Algeria
        "2026_Algeria",
        "2026_SaharanAlgeria",
        # Angola
        "2026_Angola",
        "2026_EastAngola",
        # Benin
        "2026_TogoBenin",
        # Botswana
        "2026_Botswana",
        # Burkina Faso
        "2026_BurkinaFaso",
        # Cabo Verde
        "2026_CaboVerde",
        # Cameroon
        "2026_Cameroon",
        "2026_WestCameroon",
        # Central African Republic
        "2026_CentralAfricanRepublic",
        "2026_Logone",
        # Chad
        "2026_Chad",
        "2026_NorthernChad",
        # Comoros
        "2026_Ratnakara",
        # Congo
        "2026_Kinshasa",
        "2026_Kisangani",
        "2026_Lubumbashi",
        # Djibouti
        "2026_Djibouti",
        # Egypt
        "2026_Alexandria",
        "2026_Cairo",
        "2026_Luxor",
        # Equatorial Guinea
        "2026_EquatorialGuinea",
        # Eritrea
        "2026_Eritrea",
        # Eswatini
        "2026_Eswatini",
        # Ethiopia
        "2026_DireDiwa",
        "2026_Ethiopia",
        "2026_Mekelle",
        # France
        "2026_FrenchRatnakara",  # overseas
        # Gabon
        "2026_Libreville",
        # Ghana
        "2026_Accra",
        # Guinea
        "2026_Guinea",
        # Guinea-Bissau
        "2026_GuineaBissau",
        # Ivory Coast
        "2026_IvoryCoast",
        # Kenya
        "2026_Kenya",
        "2026_Mombasa",
        # Lesotho
        "2026_Lesotho",
        # Liberia
        "2026_Liberia",
        # Libya
        "2026_Cyrenaica",
        "2026_Libya",
        # Madagascar
        "2026_Madagascar",
        # Malawi
        "2026_Malawi",
        # Mali
        "2026_Gao",
        "2026_Mali",
        # Mauritania
        "2026_Mauritania",
        # Mauritius
        "2026_Mauritius",
        # Morocco
        "2026_Rabat",
        "2026_WesternSahara",
        # Mozambique
        "2026_Mozambique",
        "2026_NorthMozambique",
        # Namibia
        "2026_Namibia",
        # Niger
        "2026_Niger",
        # Nigeria
        "2026_Kano",
        "2026_Lagos",
        "2026_PortHarcourt",
        # Republic of the Congo
        "2026_Brazzaville",
        # Rwanda-Burundi
        "2026_Kigali",
        # Senegal
        "2026_Senegambia",
        # Seychelles
        "2026_Seychelles",
        # Sierra Leone
        "2026_SierraLeone",
        # Somalia
        "2026_Somalia",
        # Somaliland
        "2026_Somaliland",
        # South Africa
        "2026_CapeTown",
        "2026_Johannesburg",
        # South Sudan
        "2026_SouthSudan",
        # Sudan
        "2026_Darfur",
        "2026_NorthernSudan",
        "2026_Sudan",
        # São Tomé and Príncipe
        "2026_SaoTomePrincipe",
        # Tanzania
        "2026_Tanzania",
        "2026_WestTanzania",
        "2026_Zanzibar",
        # The Gambia
        "2026_Gambia",
        # Togo
        "2026_Togo",
        # Tunisia
        "2026_Tunisia",
        # Uganda
        "2026_Uganda",
        # Zambia
        "2026_Zambia",
        # Zimbabwe
        "2026_Zimbabwe",
    ),
    WorldArea.EAST_ASIA: (
        # China
        "2026_Anhui",
        "2026_Beijing",
        "2026_Chongqing",
        "2026_Fujian",
        "2026_Gansu",
        "2026_Guangzhou",
        "2026_Guizhou",
        "2026_Hangzhou",
        "2026_HongKong",
        "2026_Hunan",
        "2026_InnerMongolia",
        "2026_Jilin",
        "2026_Liaoning",
        "2026_Manchuria",
        "2026_Nanchang",
        "2026_Nanning",
        "2026_Qinghai",
        "2026_Shandong",
        "2026_Shanghai",
        "2026_Shanxi",
        "2026_Tibet",
        "2026_Wuhan",
        "2026_Xian",
        "2026_Xinjiang",
        "2026_Yunnan",
        "2026_Zhengzhou",
        # Japan
        "2026_Hokkaido",
        "2026_KyushuandShikoku",
        "2026_NorthHonshu",
        "2026_Ryukus",
        "2026_SouthHonshu",
        # North Korea
        "2026_NorthKorea",
        # South Korea
        "2026_SouthKorea",
        # Taiwan
        "2026_Taiwan",
    ),
    WorldArea.SOUTH_SOUTHEAST_ASIA_OCEANIA: (
        # Afghanistan
        "2026_Afghanistan",
        # Australia
        "2026_Adelaide",
        "2026_Brisbane",
        "2026_Darwin",
        "2026_Melbourne",
        "2026_Sydney",
        "2026_Westralia",
        # Bangladesh
        "2026_Bangladesh",
        # Bhutan
        "2026_Bhutan",
        # Brunei Darussalam
        "2026_Brunei",
        # Cambodia
        "2026_Cambodia",
        # France
        "2026_FrenchPacific",  # overseas
        # India
        "2026_AndhraPradesh",
        "2026_ArunchalPradesh",
        "2026_Assam",
        "2026_Bangalore",
        "2026_Bihar",
        "2026_Chennai",
        "2026_Faridabad",
        "2026_Gujarat",
        "2026_Hyderabad",
        "2026_Indore",
        "2026_Jaipur",
        "2026_JammuandKashmir",
        "2026_Kolkata",
        "2026_Mumbai",
        "2026_NewDelhi",
        "2026_Odisha",
        "2026_Raipur",
        # Indonesia
        "2026_Aceh",
        "2026_Borneo",
        "2026_Java",
        "2026_LesserSundas",
        "2026_MoluccasandSulawesi",
        "2026_NewGuinea",
        "2026_Sulawesi",
        "2026_Sumatra",
        # Laos
        "2026_Laos",
        # Malaysia
        "2026_MalayPeninsula",
        "2026_SarawakandSabah",
        # Maldives
        "2026_Maldives",
        # Melanesian States
        "2026_Melanesia",
        # Micronesian States
        "2026_Micronesia",
        # Myanmar
        "2026_Myanmar",
        "2026_UpperMyanmar",
        # Nepal
        "2026_Himalayas",
        # New Zealand
        "2026_NewZealand",
        "2026_TeWaipounamu",
        # Pakistan
        "2026_Baluchistan",
        "2026_Peshawar",
        "2026_Punjab",
        "2026_Sindh",
        # Papua New Guinea
        "2026_PortMorseby",
        # Philippines
        "2026_Luzon",
        "2026_ViasyasyMindanao",
        "2026_Visayas",
        # Polynesian States
        "2026_Polynesia",
        # Singapore
        "2026_Singapore",
        # Sri Lanka
        "2026_SriLanka",
        # Thailand
        "2026_Bangkok",
        "2026_ChiangMai",
        # Timor-Leste
        "2026_TimorLeste",
        # United States of America
        "2026_AmericanPacific",  # overseas
        # Vietnam
        "2026_Hanoi",
        "2026_HoChiMinhCity",
    ),
    WorldArea.NORTH_AMERICA: (
        # Bahamas
        "2026_Bahamas",
        # Belize
        "2026_Belize",
        # Canada
        "2026_Alberta",
        "2026_BritishColumbia",
        "2026_CanadianArctic",
        "2026_Halifax",
        "2026_Laurentia",
        "2026_Manitoba",
        "2026_Ontario",
        "2026_Prairies",
        "2026_Yukon",
        # Costa Rica
        "2026_CostaRica",
        # Cuba
        "2026_Cuba",
        # Denmark
        "2026_Greenland",  # overseas
        # Dominican Republic
        "2026_EastHispanola",
        # El Salvador
        "2026_ElSalvador",
        # France
        "2026_FrenchWestIndies",  # overseas
        # Guatemala
        "2026_Guatemala",
        # Haiti
        "2026_WestHispanola",
        # Honduras
        "2026_Honduras",
        # Jamaica
        "2026_Jamaica",
        # Lesser Antilles States
        "2026_WestIndies",
        # Mexico
        "2026_Merida",
        "2026_MexicoCity",
        "2026_Monterrey",
        "2026_Tijuana",
        # Netherlands
        "2026_DutchCaribbean",  # overseas
        # Nicaragua
        "2026_Nicaragua",
        # Panama
        "2026_Panama",
        # United Kingdom
        "2026_BritishWestIndies",  # overseas
        # United States of America
        "2026_Alaska",
        "2026_AmericanCaribbean",
        "2026_Boise",
        "2026_California",
        "2026_Cascadia",
        "2026_Cumberland",
        "2026_Dakota",
        "2026_Dixie",
        "2026_HighPlains",
        "2026_MississippiDelta",
        "2026_NewEngland",
        "2026_NewYork",
        "2026_RockyMountains",
        "2026_RustBelt",
        "2026_Shenandoah",
        "2026_Texas",
    ),
    WorldArea.SOUTH_AMERICA: (
        # Argentina
        "2026_GranChaco",
        "2026_Pampas",
        "2026_Patagonia",
        # Bolivia
        "2026_Bolivia",
        # Brazil
        "2026_Amazonia",
        "2026_Belem",
        "2026_Brasilia",
        "2026_Cuiaba",
        "2026_Fortaleza",
        "2026_PortoAlegre",
        "2026_Recife",
        "2026_RiodeJaneiro",
        "2026_SaoPaulo",
        # Chile
        "2026_Santiago",
        "2026_Valparaiso",
        # Colombia
        "2026_Colombia",
        "2026_Villavicencio",
        # Ecuador
        "2026_Ecuador",
        # France
        "2026_FrenchGuiana",  # overseas
        # Guyana
        "2026_Guyana",
        # Paraguay
        "2026_Paraguay",
        # Peru
        "2026_Arequipa",
        "2026_Peru",
        # Suriname
        "2026_Suriname",
        # Uruguay
        "2026_Uruguay",
        # Venezuela
        "2026_Venezuela",
    ),
}

AREA_OF_REGION: Mapping[str, WorldArea] = MappingProxyType(
    {template: area for area, templates in _BY_AREA.items() for template in templates}
)


def area_of(region_template: str | None) -> WorldArea | None:
    """``None`` for a region the table lacks, and for no region."""
    return AREA_OF_REGION.get(region_template) if region_template is not None else None
