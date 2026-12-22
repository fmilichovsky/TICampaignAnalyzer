"""The curated milestone list: which technology and project completions are turning points, and how much each matters.

The list is interpretation, not a fact of the save format and not exhaustive. A name absent here is a routine
completion and makes no milestone; a completion, of a technology or a project, is only evidence, and the milestone over
it is the judge.

A technology is major only when its completion is a change the public would notice in the world by itself, and no
other event tells that change's outcome. A step toward an outcome another event tells is minor: a mission or habitat
technology (the first-base campaign milestones and colonisation waves tell the reach), a shipbuilding or drive
technology (the first warship and fleet buildups tell the navies), a unification technology (mergers tell the map),
a reactor or confinement technique (the fusion and clean-energy milestones tell the power). It stays minor also in a
campaign where that outcome never comes: an unused unlock is even less of a development. A capability that only
multiplies research or industry is minor too, however much the concept means in the real world. Antimatter is
minor until an event tells its production: the unlocks say the capability exists, not that humanity uses it.

Projects are judged apart from technologies: a faction completes a project for itself, and several factions can
complete the same one. A project is listed only when the public saw it done and no other event tells it: a
mega-engineering crossing, a change everyone lives with, a treaty between states, the alien threat made public, and
the one faction endgame proclaimed in public. Everything else a faction completes is its own business: its path
commitments and endgames (they plan a victory, they do not win it), its covert capabilities and alien research, the
claims of unifications and breakups (mergers and breakups tell the map), and the hulls, drives and modules that
other events tell as objects. Only the campaign's first completion of a listed project is a milestone: the public
meets fusion on its grids once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ..kinds.technology import FACTION_PROJECT_COMPLETED
from ..kinds.technology import TECHNOLOGY_COMPLETED as TECHNOLOGY_COMPLETED_KIND
from ..model.events import Event, Significance

TECHNOLOGY_COMPLETED = TECHNOLOGY_COMPLETED_KIND.event_type
PROJECT_COMPLETED = FACTION_PROJECT_COMPLETED.event_type


@dataclass(frozen=True)
class Milestone:
    significance: Significance
    rationale: str


_DEFINING = Significance.CAMPAIGN_DEFINING
_MAJOR = Significance.MAJOR
_MINOR = Significance.MINOR


def _tier(significance: Significance, entries: Mapping[str, str]) -> dict[str, Milestone]:
    return {name: Milestone(significance, rationale) for name, rationale in entries.items()}


MILESTONE_TEMPLATES: Mapping[str, Milestone] = MappingProxyType(
    {
        **_tier(
            _DEFINING,
            {
                # The peak of the energy tree: everything after it is refinement.
                "DeuteriumTritiumFusion": (
                    "first controlled fusion, which opens every fusion reactor family and with them the fusion drives"
                ),
            },
        ),
        **_tier(
            _MAJOR,
            {
                # Technologies: a change the public notices by itself, with no other event telling its outcome.
                "CleanEnergy": "clean energy, the end of fossil power on Earth",
                # Projects: a project the public saw done in the world, and that no other event tells.
                # Mega-engineering: one-time crossings everyone can see.
                "Project_StraitofGibraltarCrossing": "a crossing of the Strait of Gibraltar, joining Europe and Africa",
                "Project_BeringStraitCrossing": "a crossing of the Bering Strait, joining Asia and North America",
                "Project_BridgeoftheHorns": "a bridge across the Bab-el-Mandeb, joining Africa and Arabia",
                "Project_DarienGapRoad": "a road through the Darien Gap, joining Central and South America",
                "Project_MalaccaStraitBridge": "a bridge across the Strait of Malacca",
                "Project_SundaStraitBridge": "a bridge across the Sunda Strait, joining Java and Sumatra",
                "Project_StraitofTiranCauseway": "a causeway across the Strait of Tiran, joining Egypt and Arabia",
                "Project_PalkStraitBridge": "a bridge across the Palk Strait, joining India and Sri Lanka",
                "Project_NorthChannelCrossing": "a crossing of the North Channel, joining Great Britain and Ireland",
                "Project_NevelskoyStraitTunnel": "a tunnel under the Nevelskoy Strait, joining Sakhalin to Asia",
                "Project_SoyaStraitBridge": "a bridge across the Soya Strait, joining Hokkaido and Sakhalin",
                "Project_ZanzibarChannelBridge": "a bridge across the Zanzibar Channel",
                "Project_LakeTanganyikaBridge": "a bridge across Lake Tanganyika",
                "Project_TalsinkiTunnel": "a tunnel under the Gulf of Finland, joining Tallinn and Helsinki",
                "Project_WakhanCorridorProject": "a road through the Wakhan Corridor",
                "Project_DiphuPass": "a road through the Diphu Pass",
                # Earth: changes everyone lives with.
                "Project_CivilianFusionReactors": "fusion power on Earth's grids",
                "Project_MethuselahTherapies": "human life extension",
                # Treaties between states.
                "Project_GlobalArmsControlRegime": "a global arms control regime",
                "Project_GlobalCounterproliferationRegime": "a global counterproliferation regime",
                # The aliens made public.
                "Project_PublicizeAlienThreat": "the alien threat made public",
                # The one faction endgame made in public: the Protectorate's pact with the invaders.
                "Project_CoexistencePact": "a coexistence pact with the invaders, proclaimed by the Protectorate",
            },
        ),
        **_tier(
            _MINOR,
            {
                # Steps whose outcome another event tells, and capabilities the public never saw by themselves.
                # Fission and pulse propulsion: fleets tell the drives.
                "NuclearFissioninSpace": "nuclear power leaves Earth, the root of the fission and fusion lines",
                "SolidCoreFissionSystems": "the first space reactors and nuclear-thermal drives",
                "GasCoreFissionSystems": "gas-core fission, the high end of fission and a base of antimatter reactors",
                "FissionPulseDrives": "nuclear-pulse propulsion, the first high-thrust nuclear drives",
                # Fusion steps and refinements: first fusion and clean energy tell the power.
                "NuclearFusioninSpace": "the methods behind every fusion confinement technique",
                "MagneticPlasmaConfinementTechniques": "magnetic confinement, needed by tokamaks and fusion nozzles",
                "MagneticNozzles": "magnetic nozzles, which open nearly every fusion drive",
                "DeuteriumHelium3Fusion": "helium-3 fusion, and with it helium-3 mining",
                "AneutronicFusion": "aneutronic fusion, fusion power without neutron damage",
                "ProtonProtonFusion": "proton-proton fusion, the reaction of stars and the top of the fusion line",
                # Antimatter: minor until its production is told.
                "AntimatterContainment": "the first stored antimatter",
                "AntimatterMassProduction": "industrial antimatter production, the road to antimatter drives",
                "AntimatterWeaponry": "antimatter weapons",
                "AntimatterPropulsion": "antimatter drives, the top of the propulsion tree",
                # Research and industry multipliers.
                "QuantumComputing": "practical quantum computers",
                "AppliedArtificialIntelligence": "applied AI, behind automation and the hab institutes",
                "MolecularAssemblers": "nanotechnology: matter assembled molecule by molecule",
                "ClimateChangeMitigation": "the means to reverse climate change",
                # Reach and habitats: the first-base milestones and colonisation waves tell the reach.
                "MissiontotheMoon": "the Moon opened to habitats",
                "MissiontoMars": "Mars opened to habitats",
                "MissiontoJupiter": "the Jovian system opened to habitats",
                "MissiontotheOuterPlanets": "the outer planets opened to habitats",
                "OutpostHabs": "the first habitats on other bodies",
                "SpaceMiningandRefining": "off-world mining and refining",
                "IndustrializationofSpace": "industry in space: shipyards and orbital construction",
                "ColonyHabs": "permanent colonies, the largest surface habitats",
                "OrbitalTorusHabs": "ring habitats, the largest orbital stations",
                # Shipbuilding and navies: the first warship and fleet buildups tell the navies.
                "OrbitalShipbuilding": "the first ships built in orbit",
                "ImprovedShipbuildingTechniques": "the shipbuilding that opens capital hulls",
                "TitanicSpacecraft": "the largest hulls",
                "MilitarizationofSpace": "armed space activity and space marines",
                "SpaceNavies": "standing navies in space",
                # Geopolitics: mergers and breakups tell the map.
                "UnityMovements": "the regional unification projects",
                "GreatNations": "the continental unification projects",
                "FallofEmpires": "the breakup projects of the great powers",
                # Propulsion and fission stepping stones.
                "DeepSpacePropulsionConcepts": "the concepts behind every deep-space drive",
                "ElectromagneticPropulsion": "electromagnetic propulsion",
                "ElectrostaticPropulsion": "ion drives",
                "MoltenCoreFissionSystems": "molten-core fission",
                "AdvancedFissionSystems": "advanced fission, the top of the fission line",
                "HeavyPulsedPropulsion": "heavy nuclear-pulse propulsion",
                # Fusion techniques.
                "Tokamaks": "tokamak fusion reactors",
                "InertialPlasmaConfinementTechniques": "inertial confinement fusion",
                "ZPinchTechniques": "z-pinch fusion",
                "ElectrostaticPlasmaConfinement": "electrostatic confinement fusion",
                "DeuteriumDeuteriumFusion": "deuterium-deuterium fusion",
                "TerawattFusionReactors": "terawatt fusion reactors",
                # Weapons.
                "HighEnergyLasers": "high-energy lasers",
                "ArcLasers": "arc lasers",
                "PhasedArrayLasers": "phased-array lasers",
                "ParticleCannon": "particle beams",
                "MassDrivers": "mass drivers",
                "Railguns": "railguns",
                "Coilguns": "coilguns",
                "PlasmaWeapons": "plasma weapons",
                "UltravioletCombatLasers": "ultraviolet combat lasers",
                "TargetedBiologicalWarfare": "targeted biological weapons",
                # Computing.
                "PhotonicComputing": "photonic computing",
                "AdvancedNeuralNetworks": "advanced neural networks",
                "Cybernetics": "cybernetics",
                "QuantumEncryption": "quantum encryption",
                "WhiteCollarAutomation": "automation of office work",
                "AdministrationAlgorithms": "algorithmic administration",
                # Life and habitats.
                "SettlementHabs": "settlements, the middle surface habitats",
                "OrbitalRingHabs": "orbitals, the middle orbital stations",
                "ExtendedSpaceSurvival": "long-term survival in space",
                "DesignerLifeforms": "designer life forms",
                "Genies": "genetically engineered humans",
                "MindandMachine": "the merging of mind and machine",
                # Materials.
                "CarbonNanotubes": "carbon nanotubes",
                "Superalloys": "superalloys",
                "AdvancedAtomicManipulation": "atomic-scale manipulation",
                "AdvancedSuperconductors": "advanced superconductors",
                "SuperconductingMagnets": "superconducting magnets",
                "HighTemperatureSuperconductors": "high-temperature superconductors",
                "Diamondoids": "diamondoid materials",
                # Military.
                "PrinciplesofSpaceWarfare": "the doctrine that opens space warfare",
                "TerrestrialMilitaryScience": "military science against the alien threat on Earth",
                "ArrivalSecurity": "security against the alien threat",
                "NetworkedGlobalDefense": "a networked global defense",
                "FleetLogistics": "fleet logistics",
                # Space and missions.
                "MissionToSpace": "the first step to space",
                "AdvancedHeatManagementConcepts": "the heat management behind reactors and radiators",
                "InSituResourceUtilization": "living off local resources in space",
                "MissiontotheAsteroids": "the asteroid belt opened to habitats",
                "MissiontoVenus": "Venus opened to habitats",
                "MissiontotheInnerPlanets": "Mercury opened to habitats",
                "MissiontoSaturn": "the Saturnian system opened to habitats",
                # Vague social stepping stones: wide gateways, little concrete capability of their own.
                "WeAreNotAlone": "the acknowledgement that humanity is not alone",
                "AdAstra": "the turn of humanity's ambitions to space",
                "DirectedSpaceResearch": "directed research in space",
                "ArrivalInternationalDevelopment": "international development after the arrival",
                "SpaceCommerce": "commerce in space",
                "OurSpaceFuture": "humanity's future in space",
                "ArrivalGovernance": "governance after the arrival",
                "IntegratedEarthSpaceEconomy": "an integrated Earth and space economy",
                "InterplanetaryPolities": "polities across the planets",
                "Accelerando": "the accelerating pace of change",
                "IndependenceMovements": "the independence movement projects",
            },
        ),
    }
)


def completed_template(event: Event) -> str | None:
    if event.event_type == PROJECT_COMPLETED:
        name = event.attribute("project")
        return name if isinstance(name, str) else None
    if event.event_type == TECHNOLOGY_COMPLETED and event.entities:
        return event.entities[0].entity_id.key
    return None


def milestone_of(event: Event) -> Milestone | None:
    name = completed_template(event)
    return MILESTONE_TEMPLATES.get(name) if name is not None else None
