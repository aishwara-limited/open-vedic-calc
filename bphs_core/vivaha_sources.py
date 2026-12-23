"""What each tradition vetoes, scores or leaves open for a wedding, and who says so.

This one table is read twice. The README's table and its list of sources are printed
from it (``python -m bphs_core.vivaha_sources`` rewrites them), and the response's
``disputed_rules`` is every cell of it that is open. So the page and the answer cannot
tell two stories. ``tests/test_vivaha_sources.py`` holds both to it, and holds it to the
engine: every rule that can veto a minute has a row.

A cell is OPEN when the tradition's own sources disagree or are silent. Its reason then
names the sources that disagree, or says that none was found. The reading in force is
still the profile's default (``vivaha._PROFILE_DEFAULTS``): nothing here changes a verdict.

The sources were read as extracts returned by a search, not as opened pages. "No source
was found" means just that. It does not mean that none exists.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Source:
    name: str                                  # how a reason names it
    what: str
    links: tuple[tuple[str, str], ...]


SOURCES: dict[int, Source] = {
    1: Source("Muhurta Chintamani",
              "marriage chapter, verses 13, 44, 46-47, 55, 67, 73-74 and 84-91", (
                  ("edition 1", "https://archive.org/details/muhurta-chintamani-hindi"),
                  ("edition 2", "https://archive.org/details/UCCy_muhurta-chintamani-of-rama-"
                                "daivajnya-with-commentary-by-pyarelal-mishra-chhannul"))),
    2: Source("Drik Panchang", "its rules and its yearly list", (
        ("rules", "https://www.drikpanchang.com/shubh-dates/info/"
                  "choosing-auspicious-marriage-date.html"),
        ("yogas", "https://www.drikpanchang.com/panchang/yoga/prohibited-marriage-yoga.html"),
        ("rising signs", "https://www.drikpanchang.com/shubh-dates/sanskara/marriage/"
                         "vivaha-muhurat-dates.html"),
        ("yearly list", "https://www.drikpanchang.com/shubh-dates/"
                        "shubh-marriage-dates-with-muhurat.html?year=2027"))),
    3: Source("Asta tables", "Drik Panchang on the setting and rising of the two stars", (
        ("Venus", "https://www.drikpanchang.com/planet/asta/shukra-asta-date-time.html"),
        ("Jupiter", "https://www.drikpanchang.com/planet/asta/guru-asta-date-time.html"))),
    4: Source("Future Samachar", "a Hindi astrology magazine", (
        ("1", "https://www.futuresamachar.com/hi/marriage-muhurata-1527"),
        ("2", "https://www.futuresamachar.com/hi/auspicious-muhurt-for-marriage-1197"))),
    5: Source("Raghunatha Iyer almanac",
              "the Vakya almanac of Kokuvil, Jaffna, for 2023-24, printed pages 25, 78 and 79", (
                  ("Noolaham library", "https://www.noolaham.org/wiki/index.php/"
                                       "சோபகிருது_வருஷ_வாக்கிய_பஞ்சாங்கம்_2023-2024"),)),
    6: Source("nithramatrimony", "a Tamil matrimony site", (
        ("wedding times", "https://nithramatrimony.net/horoscope/"
                          "thirumana-suba-muhurtham-kurikka-therinthu-kolla-vendiyavai"),)),
    7: Source("mronlineastro", "a Tamil astrology site", (
        ("Tamil", "https://mronlineastro.com/weddingdatefixing2"),
        ("English", "https://mronlineastro.com/en/wedding-date-fixing"))),
    8: Source("Dinakaran", "a Tamil newspaper", (
        ("1", "https://m.dinakaran.com/article/news-detail/545524"),
        ("2", "https://www.dinakaran.com/good-time-to-confirm-marriage-bond/"))),
    9: Source("Divaina", "a Sinhala newspaper, on the kona months; the wedding days of its "
              "weekly column are in `tests/goldens/vivaha_published_days.json`", (
                  ("103299", "https://www.divaina.lk/nakatha/103299"),
                  ("11107", "https://www.divaina.lk/extras/11107"),
                  ("122101", "https://www.divaina.lk/nakatha/122101"))),
    10: Source("Raman", "B. V. Raman, *Muhurtha*", (
        ("scan", "https://archive.org/details/in.ernet.dli.2015.128092"),
        ("web copy", "https://astrologerjolly.tripod.com/muhurtha.htm"))),
    11: Source("Brihat Samhita", "103.8", (
        ("translation",
         "https://www.wisdomlib.org/hinduism/book/brihat-samhita/d/doc229367.html"),)),
    12: Source("Sithmalaya", "a Sinhala magazine, on the time of a wedding", (
        ("article", "https://www.sithmalyaya.com/article/wedding/other/56"),)),
    13: Source("Daily Mirror", "a Sri Lankan newspaper", (
        ("stars", "https://www.dailymirror.lk/jyotisha-news/"
                  "Significance-of-Nakshatra-in-Marriage-Muhurta/312-206681"),
        ("ten faults", "https://www.dailymirror.lk/print/jyotisha-news/"
                       "Dasa-Maha-Dosha-that-spell-failure-or-doom/312-195271"))),
    14: Source("Daily News", "a Sri Lankan newspaper", (
        ("article", "https://dailynews.lk/2024/05/17/features/543136/"
                    "muhurtha-or-auspicious-time-for-marriage-part-2/"),)),
    15: Source("Kanyasasi", "a Tamil astrology site, on the setting of Venus", (
        ("article", "https://kanyasasi.com/index.php/articles/87-sukra-asthamanam"),)),
    16: Source("tamildot", "a Tamil calendar of muhurtham days, which may not be meant for "
               "weddings alone", (
                   ("calendar", "https://calendar.tamildot.com/subha-muhurtham-dates"),)),
    17: Source("Dinamina", "a Sinhala newspaper", (
        ("archive", "https://archives1.dinamina.lk/2017/09/06/"
                    "%E0%B7%80%E0%B7%92%E0%B7%81%E0%B7%9A%E0%B7%82%E0%B7%8F%E0%B6%82%E0%B6%9C/40482"),)),
}


@dataclass(frozen=True)
class Cell:
    """One rule in one tradition: what is done, who says so, and why it is open."""
    does: str
    sources: tuple[int, ...] = ()
    open: str | None = None


@dataclass(frozen=True)
class Row:
    label: str
    rules: tuple[str, ...]                     # the rule names of a verdict, the served one first
    disagreement: str | None                   # the variant that selects it, None when fixed
    north: Cell
    tamil: Cell
    tamil_jaffna: Cell
    sinhala: Cell


PROFILES = ("north", "tamil", "tamil_jaffna", "sinhala")
_WHOSE = {"north": "northern", "tamil": "Tamil Nadu", "tamil_jaffna": "Jaffna",
          "sinhala": "Sinhala"}


def none_found(profile: str, on: str) -> str:
    return f"No {_WHOSE[profile]} source was found on {on}."


def _silent(profile: str, does: str, on: str) -> Cell:
    return Cell(does, (), none_found(profile, on))


_NOT_USED = Cell("not used")

RULES: tuple[Row, ...] = (
    Row("Closed solar months", ("solar_month",), "D3",
        north=Cell("Cancer to Libra, Sagittarius, Pisces", (1, 2),
                   "Muhurta Chintamani and Drik Panchang's rules page close Libra. Drik "
                   "Panchang's own yearly list opens it after Chaturmas."),
        tamil=Cell("Cancer, Virgo, Sagittarius", (6,)),
        tamil_jaffna=Cell("the same; Gemini, Leo and Pisces middling", (5,)),
        sinhala=Cell("Gemini, Virgo, Sagittarius, Pisces", (9, 17),
                     "Divaina's articles close the four kona months, but its wedding column "
                     "offers two days in Gemini. Dinamina prints an article that calls the kona "
                     "ban a myth.")),
    Row("Extra lunar month", ("adhika_masa",), "D25",
        north=Cell("veto", (1, 2)),
        tamil=Cell("veto", (6,),
                   "nithramatrimony bars only some of the extra months and does not say which. "
                   "The reading in force bars them all."),
        tamil_jaffna=Cell("veto", (5,),
                          "The Raghunatha Iyer almanac lists no wedding in the extra month of its "
                          "year, but the Sun was in Cancer then, a month it closes anyway."),
        sinhala=Cell("veto", (9,),
                     "No Sinhala source was found that bars it, and six of the 35 wedding days in "
                     "Divaina's column fall in one.")),
    Row("Chaturmas", ("chaturmas",), "D20",
        north=Cell("veto, to the first sunrise of Kartika Shukla Dwadashi", (2,),
                   "Drik Panchang's list for 2027 has a wedding on 10 November, before the "
                   "Dwadashi sunrise at which the reading in force opens the season."),
        tamil=_NOT_USED, tamil_jaffna=_NOT_USED, sinhala=_NOT_USED),
    Row("Twelve hours either side of a sankranti", ("sankranti",), None,
        north=Cell("veto", (4,)),
        tamil=_silent("tamil", "veto", "the sankranti"),
        tamil_jaffna=Cell("veto", (5,),
                          "The Raghunatha Iyer almanac lists two wedding days, 17 September 2023 "
                          "and 13 April 2024, that touch a sankranti as this engine computes it. "
                          "It reckons the Sun by another method."),
        sinhala=_silent("sinhala", "veto", "the sankranti")),
    Row("A date with a visible eclipse", ("eclipse",), None,
        north=Cell("veto", (4,)),
        tamil=Cell("veto", (7,)),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "eclipses"),
        sinhala=_silent("sinhala", "veto", "eclipses")),
    Row("The three days either side of an eclipse", ("eclipse_vedha",), "D9",
        north=Cell("score", (4,),
                   "Future Samachar calls three days before an eclipse and seven after it bad. "
                   "The reading in force lowers the score for three either side."),
        tamil=Cell("score", (7,),
                   "mronlineastro says to avoid seven days either side of an eclipse. The "
                   "reading in force lowers the score for three."),
        tamil_jaffna=_silent("tamil_jaffna", "score", "the days beside an eclipse"),
        sinhala=_silent("sinhala", "score", "the days beside an eclipse")),
    Row("Tuesday", ("tuesday",), "D5",
        north=Cell("score", (2, 10),
                   "Raman rejects Tuesday. Drik Panchang prefers other days but lists weddings "
                   "on it."),
        tamil=Cell("veto", (6, 7, 8)),
        tamil_jaffna=Cell("veto", (5,)),
        sinhala=Cell("veto", (9, 12),
                     "Sithmalaya calls Tuesday bad only together with certain stars and rising "
                     "signs, and Divaina's column offers one Tuesday.")),
    Row("New moon", ("amavasya",), None,
        north=Cell("veto", (2,)),
        tamil=Cell("veto", (6, 7)),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "the new moon"),
        sinhala=Cell("veto", (12,))),
    Row("Full moon", ("purnima",), "D4",
        north=Cell("not barred", (2, 10),
                   "Raman is quoted as avoiding the full moon. Drik Panchang does not name it "
                   "among the tithis it calls bad."),
        tamil=Cell("not barred", (7,),
                   "mronlineastro avoids the full moon. The reading in force does not bar it."),
        tamil_jaffna=_silent("tamil_jaffna", "not barred", "the full moon"),
        sinhala=Cell("veto", (12,))),
    Row("Rikta tithis (4th, 9th, 14th)", ("rikta_tithi",), "D2",
        north=Cell("score", (2, 4, 10),
                   "Raman and Future Samachar reject them. Drik Panchang calls them bad, and its "
                   "yearly list does not test them."),
        tamil=Cell("veto", (6, 7, 16),
                   "nithramatrimony bars the 9th and the 14th, mronlineastro bars the 4th and "
                   "the 9th and recommends the 14th, and four of the 62 muhurtham days of the "
                   "tamildot calendar lie wholly in one."),
        tamil_jaffna=Cell("veto", (5,),
                          "No Jaffna source was found that states the rule. One of the 16 wedding "
                          "days of the Raghunatha Iyer almanac touches a Rikta tithi in the "
                          "allowed hours, for part of them."),
        sinhala=Cell("veto", (9, 12, 13),
                     "Sithmalaya and the Daily Mirror reject them, and one day in Divaina's "
                     "wedding column lies wholly in one.")),
    Row("8th tithi (Ashtami); the 9th where Rikta is only scored", ("ashtami", "navami"), "D6",
        north=Cell("score", (2, 10),
                   "Raman is quoted as avoiding the 8th. Drik Panchang does not name it among "
                   "the tithis it calls bad."),
        tamil=Cell("veto", (6,)),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "the 8th tithi"),
        sinhala=Cell("score", (12,),
                     "Sithmalaya rejects the four poya tithis, and the 8th is one of them. The "
                     "reading in force only lowers the score.")),
    Row("Dagdha and Hutashana (weekday with tithi)", ("dagdha_tithi", "hutashana"), "D22",
        north=Cell("score", (2,),
                   "Drik Panchang's list does not test them, and no other northern source was "
                   "found on them."),
        tamil=_silent("tamil", "veto", "the Dagdha and Hutashana days"),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "the Dagdha and Hutashana days"),
        sinhala=Cell("veto", (13,),
                     "The Daily Mirror counts Dagdha among ten faults. No Sinhala source was "
                     "found on Hutashana.")),
    Row("Rahu kalam, Yamagandam, Gulika, Durmuhurtam, Varjyam",
        ("rahu_kalam", "yamagandam", "gulika_kalam", "durmuhurtam", "varjyam"), "D23",
        north=Cell("score", (2,)),
        tamil=Cell("veto", (6, 7, 8)),
        tamil_jaffna=Cell("veto, Gulika score", (5,)),
        sinhala=_silent("sinhala", "veto", "these windows for a wedding")),
    Row("Saturday's Durmuhurtam", ("durmuhurtam",), "D21",
        **{p: Cell("the first three of the day's fifteen muhurtas", (),
                   "Tables place it at the first two of the day's fifteen muhurtas or at the "
                   "third, and the reading in force takes both. " + none_found(p, "which is right"))
           for p in PROFILES}),
    Row("Clock hours searched", ("allowed_hours",), "D13",
        north=Cell("the whole day"),
        **{p: _silent(p, "04:30 to 19:00", "the hours 04:30 to 19:00; a request can ask for "
                      "others") for p in PROFILES[1:]}),
    Row("The Moon's star", ("nakshatra",), "D7",
        north=Cell("veto outside the eleven", (2,)),
        tamil=Cell("veto outside the eleven", (16,),
                   "The tamildot calendar uses seven more stars. Twenty of its 62 muhurtham days "
                   "have none of the eleven, but it may not be meant for weddings alone."),
        tamil_jaffna=Cell("veto outside the eleven", (5,)),
        sinhala=Cell("veto outside the eleven", (9, 13),
                     "The Daily Mirror allows only eleven stars. Five of the 35 wedding days in "
                     "Divaina's column have none of them.")),
    Row("Magha and Mula pada 1, Revati pada 4", ("gandanta_pada",), None,
        north=Cell("veto", (4,)),
        tamil=_silent("tamil", "veto", "these padas"),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "these padas"),
        sinhala=Cell("veto", (12, 13))),
    Row("Vyatipata, Vaidhriti and five more yogas", ("prohibited_yoga", "vyatipata_vaidhriti"),
        None,
        north=Cell("veto", (2,),
                   "Drik Panchang names nine yogas and says that only a part of each need be "
                   "avoided. The reading in force bars seven of them for their whole length."),
        tamil=_silent("tamil", "veto", "these yogas"),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "these yogas"),
        sinhala=Cell("veto", (9,),
                     "No Sinhala source was found that bars them, and three of the 35 wedding "
                     "days in Divaina's column lie wholly in one.")),
    Row("Vishti (Bhadra) karana", ("vishti",), "D10",
        north=Cell("veto", (2, 4)),
        tamil=_silent("tamil", "veto", "Vishti"),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "Vishti"),
        sinhala=Cell("veto", (13,))),
    Row("Shakuni, Chatushpada and Naga karanas", ("fixed_karana",), None,
        north=Cell("veto", (2,)),
        tamil=_silent("tamil", "veto", "these karanas"),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "these karanas"),
        sinhala=_silent("sinhala", "veto", "these karanas")),
    Row("Venus or Jupiter near the Sun", ("combust",), "D24",
        north=Cell("veto while the star is set", (2, 3),
                   "Drik Panchang's Asta tables close the days the star is not seen at the venue, "
                   "which can last months as far north as London. No other northern source was "
                   "found that measures it by the venue."),
        tamil=Cell("veto within the orb", (15, 16),
                   "Kanyasasi reports the ban but does not hold it absolute, and nine of the 62 "
                   "muhurtham days of the tamildot calendar fall within the orb."),
        tamil_jaffna=Cell("score", (5,)),
        sinhala=Cell("veto within the orb", (9,),
                     "No Sinhala source was found that states the ban, and six of the 35 wedding "
                     "days in Divaina's column fall wholly within the orb.")),
    Row("Days either side of that", ("combust_buffer",), "D8",
        north=Cell("veto, 3 days", (2,)),
        tamil=_NOT_USED, tamil_jaffna=_NOT_USED, sinhala=_NOT_USED),
    Row("Star and Moon of each partner", ("chandra_bala", "tara_bala"), "D26",
        north=Cell("one of the two is enough", (2,),
                   "Drik Panchang asks for one of the two for each partner. No other northern "
                   "source was found on whether one is enough."),
        tamil=Cell("star veto; Moon veto in the 8th, score in the 4th and 12th", (7, 8)),
        tamil_jaffna=Cell("the same", (5,)),
        sinhala=_silent("sinhala", "both veto", "whether the 4th and the 12th Moon bar a day "
                        "whose star is good")),
    Row("The bad stars counted again (2nd and 3rd nine)", ("tara_bala",), "D27",
        north=_silent("north", "veto", "whether the repeats bar a day"),
        tamil=Cell("veto", (7,),
                   "mronlineastro counts the stars by nines, so every repeat is bad, but its list "
                   "of barred stars has only some of the repeats."),
        tamil_jaffna=Cell("score", (5,)),
        sinhala=_silent("sinhala", "veto", "whether the repeats bar a day")),
    Row("A partner's own birth star", ("janma_tara",), "D16",
        north=_silent("north", "score", "the partners' own birth stars"),
        tamil=Cell("score", (7, 8),
                   "mronlineastro and Dinakaran say to avoid the partners' own birth stars "
                   "altogether. The reading in force only lowers the score."),
        tamil_jaffna=Cell("veto for the groom but for the 10th, score for the bride", (5,),
                          "The Raghunatha Iyer almanac has exceptions for the bride's own star "
                          "that could not be read. The reading in force lowers her score."),
        sinhala=_silent("sinhala", "score", "the partners' own birth stars")),
    Row("Panchaka", ("panchaka",), "D12",
        north=Cell("Mrityu by the Sun's degree, veto", (1, 2, 4),
                   "Muhurta Chintamani and Future Samachar bar Mrityu by the Sun's degree. Drik "
                   "Panchang's list does not test it."),
        tamil=Cell("Mrityu and Roga by the lagna, veto", (7, 8, 10)),
        tamil_jaffna=_silent("tamil_jaffna", "the same", "panchaka"),
        sinhala=_silent("sinhala", "score", "panchaka")),
    Row("Lagna and navamsa both in the avoided class", ("lagna_class",), "D32",
        north=Cell("score", (2, 10)),
        tamil=Cell("veto", (7, 8),
                   "mronlineastro avoids Aries, Leo and Scorpio. Dinakaran calls Taurus and "
                   "Aquarius the best and accepts Leo and Scorpio. The reading in force avoids "
                   "Aries, Leo, Scorpio, Capricorn and Aquarius."),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "good and bad rising signs"),
        sinhala=Cell("veto", (12,),
                     "Sithmalaya counts Leo among the good rising signs. The reading in force "
                     "avoids it.")),
    Row("The navamsa alone", ("navamsa",), "D33",
        north=Cell("not barred", (1, 2),
                   "Muhurta Chintamani admits only five navamsas. Drik Panchang's list does not "
                   "test the rising sign at all."),
        tamil=_NOT_USED, tamil_jaffna=_NOT_USED,
        sinhala=Cell("not barred", (14,),
                     "The Daily News quotes a verse that admits only four navamsas. The reading "
                     "in force uses the navamsa only for its class.")),
    Row("The water-to-fire edge of the lagna", ("lagna_gandanta",), None,
        north=Cell("veto", (4,)),
        **{p: _silent(p, "veto", "the gandanta of the lagna") for p in PROFILES[1:]}),
    Row("Malefic in the lagna", ("malefic_in_lagna",), "D34",
        north=Cell("veto", (1, 10)),
        tamil=Cell("veto", (7,)),
        tamil_jaffna=Cell("veto", (5,),
                          "The Raghunatha Iyer almanac offers windows with the Sun or a node "
                          "rising."),
        sinhala=_silent("sinhala", "veto", "a malefic in the lagna")),
    Row("Malefic in the 7th", ("malefic_in_7",), None,
        north=Cell("veto", (1, 10)),
        tamil=Cell("veto", (6, 7)),
        tamil_jaffna=_silent("tamil_jaffna", "veto", "a malefic in the 7th"),
        sinhala=Cell("veto", (12,))),
    Row("Malefics in the 8th", ("malefic_in_8",), "D28",
        north=Cell("Mars veto; Rahu and Ketu score; the Sun and Saturn free", (1, 11),
                   "The Brihat Samhita calls Rahu in the 8th bad. Muhurta Chintamani bars only "
                   "Mars there."),
        tamil=Cell("all veto", (6, 7)),
        tamil_jaffna=Cell("all veto", (5,)),
        sinhala=Cell("all veto", (12, 14))),
    Row("Benefic in the 7th", ("benefic_in_7",), "D15",
        north=Cell("veto", (1, 10)),
        tamil=Cell("score", (6, 7),
                   "nithramatrimony and mronlineastro want the 7th clean, which can mean empty of "
                   "every planet. The reading in force bars only malefics."),
        tamil_jaffna=Cell("score", (5,),
                          "The Raghunatha Iyer almanac offers two days with Jupiter in the 7th, "
                          "after a rite."),
        sinhala=Cell("score", (12,),
                     "Sithmalaya bars malefics in the 7th. No Sinhala source was found on "
                     "benefics there.")),
    Row("Benefic in the 8th", ("benefic_in_8",), "D15",
        north=Cell("veto", (1,)),
        tamil=Cell("veto", (6, 7)),
        tamil_jaffna=Cell("veto", (5,)),
        sinhala=Cell("score", (12,),
                     "Sithmalaya bars malefics in the 8th. No Sinhala source was found on "
                     "benefics there.")),
    Row("Kartari: malefics on both sides of the lagna or the 7th",
        ("papa_kartari", "papa_kartari_7th"), "D29",
        north=Cell("veto when they close in on the lagna, uncancelled; else score", (1, 4, 10),
                   "Raman bars any two malefics either side of the lagna. Muhurta Chintamani and "
                   "Future Samachar bar those that close in on it, with exceptions."),
        tamil=_silent("tamil", "any veto", "kartari, or on whether a benefic cancels it"),
        tamil_jaffna=Cell("score", (5,)),
        sinhala=_silent("sinhala", "any veto", "kartari, or on whether a benefic cancels it")),
    Row("Venus in the 6th, Moon in the 6th, 8th or 12th", ("venus_in_6", "moon_in_dusthana"),
        None,
        north=Cell("veto", (1, 10)),
        **{p: _silent(p, "veto", "Venus in the 6th or the Moon in the 6th or 12th")
           for p in PROFILES[1:]}),
    Row("Saturn 12th, Mars 10th, Venus 3rd, lagna lord 6th or 8th, Moon in the lagna",
        ("saturn_in_12", "mars_in_10", "venus_in_3", "lagna_lord_in_6", "lagna_lord_in_8",
         "moon_in_lagna"), "D30",
        north=Cell("veto", (1,)),
        tamil=_NOT_USED, tamil_jaffna=_NOT_USED, sinhala=_NOT_USED),
    Row("Lagna 8th from a partner's natal Moon or lagna", ("ashtama_lagna",), None,
        north=Cell("veto", (1, 2)),
        **{p: _silent(p, "veto", "the 8th rising sign from the birth sign")
           for p in PROFILES[1:]}),
    Row("A weakened planet, or friendly lords, excuses a fault", ("fault_exceptions",), "D31",
        north=Cell("yes", (1,)),
        tamil=_NOT_USED, tamil_jaffna=_NOT_USED, sinhala=_NOT_USED),
)

# Variants that say how a rule is read, or move a few points of score. They bar nothing
# on their own, so they have no row: the instant the limbs are read at (D1), the guard
# band (D11), the 2nd, 5th and 9th Moon (D17), and the two lists of signs (D18, D19).
READINGS = frozenset({"D1", "D11", "D17", "D18", "D19"})


def open_points(profile: str) -> tuple[tuple[Row, Cell], ...]:
    """Every rule the tradition's own sources leave open, in the order of the table."""
    return tuple((r, c) for r in RULES if (c := getattr(r, profile)).open is not None)


# ---------------------------------------------------------------------------
# The README
# ---------------------------------------------------------------------------

BEGIN, END = "<!-- wedding rules: begin -->", "<!-- wedding rules: end -->"


def _cell(c: Cell) -> str:
    text = f"*{c.does}*" if c.open is not None else c.does
    refs = "".join(f"[{n}]" for n in c.sources)
    return f"{text} {refs}".strip()


def markdown(selectors: dict[str, str]) -> str:
    """The README's table and its sources. *selectors* maps a disagreement id to the
    request field that selects it."""
    out = ["| Rule (variant field) | " + " | ".join(f"`{p}`" for p in PROFILES) + " |",
           "|---|" + "---|" * len(PROFILES)]
    for r in RULES:
        field = f" (`{selectors[r.disagreement]}`)" if r.disagreement else ""
        out.append(f"| {r.label}{field} | "
                   + " | ".join(_cell(getattr(r, p)) for p in PROFILES) + " |")
    out += ["", "Sources:", ""]
    for n, s in SOURCES.items():
        links = ", ".join(f"[{text}]({url})" for text, url in s.links)
        out.append(f"- [{n}] {s.name}: {s.what} ({links}).")
    return "\n".join(out)


def rebuilt(readme: str, selectors: dict[str, str]) -> str:
    """*readme* with the block between the markers written afresh."""
    pattern = re.compile(re.escape(BEGIN) + ".*?" + re.escape(END), re.S)
    if len(pattern.findall(readme)) != 1:
        raise ValueError("the README must hold the wedding rules markers exactly once")
    return pattern.sub(lambda _: f"{BEGIN}\n{markdown(selectors)}\n{END}", readme)


if __name__ == "__main__":
    from .vivaha import DISAGREEMENT_SELECTORS

    path = Path(__file__).resolve().parents[1] / "README.md"
    path.write_bytes(rebuilt(path.read_text(encoding="utf-8"),
                             DISAGREEMENT_SELECTORS).encode("utf-8"))
    sys.stdout.write(f"wrote {path}\n")
