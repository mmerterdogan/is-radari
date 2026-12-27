"""Rule-based matcher: education is never a hard filter, jobs are categorised instead.
Run: python -m pytest tests -q"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radar import match  # noqa: E402
from radar.models import Job  # noqa: E402


def J(title="Mechanical Engineer", desc="", location="İstanbul, Türkiye", company="ACME", **extra):
    return Job(source="linkedin", native_id="1", title=title, company=company, location=location, url="https://x",
               description=desc, extra=extra)


FEA_BODY = (" Responsibilities: FEA with ANSYS, SolidWorks design, static and modal analysis, prototype testing."
            " You will work closely with the design and production teams on new product programmes, prepare"
            " engineering reports and support suppliers during industrialisation.")


# ---------------------------------------------------------------- education (the user's examples)
@pytest.mark.parametrize("text, level", [
    ("Bachelor's degree in Mechanical Engineering.", "lisans"),
    ("Bachelor's or Master's degree in Mechanical Engineering.", "lisans_veya_yl"),
    ("BSc/MSc in Mechanical Engineering or related field.", "lisans_veya_yl"),
    ("Master's degree required in Mechanical Engineering.", "yl_zorunlu"),
    ("Bachelor's degree in Mechanical Engineering; a Master's degree is a plus.", "yl_tercih"),
    ("Üniversitelerin Makine Mühendisliği bölümlerinden lisans veya yüksek lisans mezunu.", "lisans_veya_yl"),
    ("Üniversitelerin Makine Mühendisliği bölümünden mezun, yüksek lisans tercih sebebidir.", "yl_tercih"),
    ("Makine Mühendisliği bölümlerinden lisans mezunu.", "lisans"),
    ("Yüksek lisans öğrencisi olmak, makine mühendisliği.", "yl_ogrencisi"),
    ("PhD in Mechanical Engineering required.", "doktora_zorunlu"),
    ("Great team, flexible hours.", "belirtilmemis"),
])
def test_education_levels(text, level):
    assert match.parse_education(J(desc=text))["level"] == level


def test_ms_office_is_not_a_masters_degree():
    assert match.parse_education(J(desc="Bachelor's degree in Mechanical Engineering. Good MS Office skills."))["level"] == "lisans"


def test_master_data_is_not_a_masters_degree():
    assert match.parse_education(J(desc="Maintain master data in SAP. Engineering degree."))["level"] == "lisans"


def test_bachelor_job_is_not_hidden_for_msc_student():
    j = match.analyze(J("Design Engineer", "Bachelor's degree in Mechanical Engineering. 0-2 years of experience." + FEA_BODY))
    assert j.category in ("dogrudan", "uygun")
    assert "Lisans mezunu kabul ediliyor" in j.category_reasons


def test_master_required_is_flagged_not_dropped():
    j = match.analyze(J("Simulation Engineer", "Master's degree required in Mechanical Engineering." + FEA_BODY))
    assert j.education["level"] == "yl_zorunlu" and j.category == "stretch"


def test_unrelated_master_field_lowers_fit():
    j = match.analyze(J("Research Engineer", "Master's degree in Chemistry required. Experience with polymer synthesis and materials."))
    assert j.education["field"] == "ilgisiz" and j.category == "dusuk"


def test_field_mechanical_or_related():
    assert match.parse_education(J(desc="Bachelor's in Mechanical or Electrical Engineering"))["field"] == "makine"
    assert match.parse_education(J(desc="Bachelor's degree in Mechatronics or a related engineering discipline"))["field"] == "ilgili"


# ---------------------------------------------------------------- experience
@pytest.mark.parametrize("title, text, fit", [
    ("Design Engineer", "0-2 years of experience in mechanical design.", "iyi"),
    ("Tasarım Mühendisi", "Yeni mezun veya deneyimsiz adaylar başvurabilir.", "iyi"),
    ("Junior Mechanical Engineer", "", "iyi"),
    ("Graduate Engineer - Mechanical", "", "iyi"),
    ("Design Engineer", "1-3 yıl deneyimli, SolidWorks.", "yakin"),
    ("Design Engineer", "Minimum 3 years of experience in product design.", "zor"),
    ("Design Engineer", "5+ years of relevant experience.", "uzak"),
    ("Senior Stress Engineer", "", "uzak"),
    ("Kıdemli Tasarım Mühendisi", "", "uzak"),
    ("Design Engineer", "Our company has over 50 years of history in the industry.", "belirtilmemis"),
])
def test_experience_fit(title, text, fit):
    assert match.parse_experience(J(title, text))["fit"] == fit


@pytest.mark.parametrize("title, fit", [
    ("Manufacturing Programs Leader - Hybrid", "uzak"), ("Experienced Mechanical Engineer", "zor"),
    ("Newly graduated Mechanical Engineers", "iyi"), ("Mechanical Engineering Graduate Programme", "iyi"),
])
def test_title_seniority_words(title, fit):
    assert match.parse_experience(J(title, ""))["fit"] == fit


def test_graduate_word_in_body_is_not_entry_level():
    e = match.parse_experience(J("Design Engineer", "You graduated from a mechanical engineering department."))
    assert e["fit"] == "belirtilmemis"


def test_language_requirement_in_title():
    j = match.analyze(J("Product Design Engineer – fluent German (m/f/d)", "Bachelor's degree in Mechanical Engineering." + FEA_BODY))
    assert j.category == "dusuk" and "Almanca" in j.gaps


def test_research_outside_mechanics_is_dropped():
    assert not match.is_relevant(J("Researcher in extractions of plant polysaccharides", "Food chemistry, polysaccharides, thermal treatment of plant materials."))
    assert match.is_relevant(J("PhD position in fatigue of additively manufactured metals", "Finite element modelling of fatigue."))


def test_technician_and_sales_are_capped():
    t = match.analyze(J("Mekanik Teknikeri", "Teknik resim, üretim süreçleri, yeni mezun."))
    s = match.analyze(J("Sales Engineer (3D Printing Solution)", "Sell additive manufacturing systems. Bachelor's in engineering."))
    assert t.category == "dusuk" and t.role_label == "Teknisyen / operatör"
    assert s.category != "dogrudan" and s.role_label == "Teknik satış"


def test_generic_mechanical_title_with_strong_overlap_is_direct():
    j = match.analyze(J("Mechanical Engineer (m/f/d)", "Junior level. Bachelor's or Master's in Mechanical Engineering. SolidWorks, modal analysis, technical drawings, CAD."
                        " You join a small team building structures for spacecraft and support testing and documentation."))
    assert j.category == "dogrudan"


def test_linkedin_mid_senior_label_is_not_treated_as_senior():
    e = match.parse_experience(J("Mechanical Engineer", "", **{"Seniority level": "Mid-Senior level"}))
    assert e["fit"] == "yakin"


def test_three_years_with_strong_overlap_is_stretch():
    j = match.analyze(J("FEA Engineer", "3-5 years of experience. Bachelor's degree in Mechanical Engineering." + FEA_BODY))
    assert j.category == "stretch"


def test_one_to_three_years_is_suitable_but_never_direct():
    j = match.analyze(J("FEA Engineer", "1-3 years of experience. Bachelor's degree in Mechanical Engineering." + FEA_BODY))
    assert j.category == "uygun"


def test_senior_roles_are_low_not_hidden():
    j = match.analyze(J("Senior FEA Engineer", "Bachelor's in Mechanical Engineering. 8+ years of experience." + FEA_BODY))
    assert j.category == "dusuk"
    assert match.is_relevant(J("Senior FEA Engineer", FEA_BODY))


def test_internship_is_tagged():
    j = match.analyze(J("Mechanical Design Intern", "Students in mechanical engineering." + FEA_BODY))
    assert j.is_internship and j.category in ("dogrudan", "uygun")


# ---------------------------------------------------------------- role coverage (user's list)
ROLES = ["Mechanical Design Engineer", "Design Engineer", "CAE Engineer", "Simulation Engineer", "FEA Engineer",
         "Structural Analysis Engineer", "Stress Engineer", "R&D Engineer", "Research & Development Engineer",
         "Product Development Engineer", "Product Design Engineer", "Manufacturing Engineer", "Production Engineer",
         "Process Engineer", "Additive Manufacturing Engineer", "Mechanical Analysis Engineer", "Test Engineer",
         "Validation Engineer", "Durability Engineer", "Automotive Engineer", "Vehicle Engineer", "Component Engineer",
         "Mechanical Systems Engineer", "CAD Engineer", "Engineering Specialist", "Junior Engineer", "Graduate Engineer",
         "Entry-Level Engineer", "Makine Mühendisi", "Ar-Ge Mühendisi", "Üretim Mühendisi", "Analiz Mühendisi"]


@pytest.mark.parametrize("title", ROLES)
def test_all_target_roles_are_recognised_and_relevant(title):
    j = J(title, "Mechanical engineering background." + FEA_BODY)
    assert match.primary_family(match.role_families(j)) != "diger"
    assert match.is_relevant(j)


@pytest.mark.parametrize("title, desc", [
    ("Sermaye Yönetimi Uzman Yardımcısı", "Bankacılık, finans"),
    ("Model", "Fashion shoot"),
    ("Sales Representative", "B2B sales"),
    ("Software Developer", "React, Node.js"),
    ("Remote Engineering Expert", "Turing is hiring experts for AI training, $50/hr"),
    ("PhD Position: Cellular Oncology", "Cancer markers and cell biology"),
    # creative "design" jobs and faculty posts that used to slip through (2026-10-24)
    ("Grafik Tasarım Stajyeri", "Adobe Illustrator ve Photoshop ile sosyal medya tasarımları. Üretim süreçlerine destek."),
    ("Game Designer – PC & Console", "Design gameplay systems and prototype levels for our next title."),
    ("Motion Graphic Designer", "After Effects animations for campaigns."),
    ("Junior Game Tester - Unreal Engine", "Test builds and report bugs."),
    ("Professor in Mechanical Engineering, especially Laser Processing and Additive Manufacturing", FEA_BODY),
    ("Assistant Professor（Division of Mechanical and Aerospace Engineering）", FEA_BODY),
    ("Tenure Track (TT) Associate Professor, Field of Electronic information", "Teaching and research."),
    ("Postdoctoral Researcher in Structural Mechanics", FEA_BODY),
])
def test_irrelevant_jobs_are_dropped(title, desc):
    assert not match.is_relevant(J(title, desc))


def test_other_discipline_kept_only_if_mechanical_accepted():
    assert not match.is_relevant(J("Electrical Design Engineer", "Bachelor's in Electrical Engineering, circuit design"))
    assert match.is_relevant(J("Electrical Design Engineer", "Bachelor's in Electrical or Mechanical Engineering"))


# ---------------------------------------------------------------- location / mode / language
@pytest.mark.parametrize("loc, mode, tier", [
    ("İstanbul, Türkiye", "ofiste", 1), ("Kağıthane", "belirtilmemis", 1), ("Gebze, Kocaeli, Türkiye", "ofiste", 2),
    ("Ankara, Türkiye", "ofiste", 2), ("Torbalı", "belirtilmemis", 2), ("Aydın", "ofiste", 3), ("Türkiye", "uzaktan", 3),
    ("Remote", "uzaktan", 4), ("EMEA", "uzaktan", 4), ("Berlin, Germany", "uzaktan", 5),
    ("Munich, Bavaria, Germany", "ofiste", 5),
])
def test_location_tiers(loc, mode, tier):
    assert match.location_tier(J(location=loc), mode) == tier


def test_empty_location_falls_back_to_search_location():
    assert match.location_tier(J(location="", query_location="Turkey"), "belirtilmemis") == 3
    assert match.location_tier(J(location="", query_location="Istanbul"), "belirtilmemis") == 1


def test_bare_district_from_turkey_search_stays_in_turkey():
    assert match.location_tier(J(location="Başiskele", query_location="Turkey"), "belirtilmemis") == 2
    assert match.location_tier(J(location="Menderes", query_location="Turkey"), "ofiste") == 2
    assert match.location_tier(J(location="Kazan", query_location="Turkey"), "belirtilmemis") == 3
    assert match.location_tier(J(location="Eindhoven Area", query_location="Netherlands"), "ofiste") == 5
    assert match.location_tier(J(location="Dublin", query_location="Ireland"), "ofiste") == 5
    # "Van" the city must not match inside "Navan" (Ireland)
    assert match.location_tier(J(location="Navan, Meath Kontluğu, İrlanda"), "ofiste") == 5


def test_country_bound_remote_is_abroad():
    assert match.location_tier(J("Field Service Engineer - UK Remote", location="Remote"), "uzaktan") == 5


@pytest.mark.parametrize("title, company", [
    ("CAM Metot Mühendisi", "Coşkunöz Aerospace"), ("Ürün ve Metot Mühendisi", "Coşkunöz Aerospace"),
    ("CAM & CNC Tezgah Mühendislik Uzmanı", "TOFAŞ Türk Otomobil Fabrikası"),
    ("Yan Sanayi Yönetimi Mühendisi", "Mercedes-Benz Türk A.Ş."), ("Undergraduate Development Program", "Toyota Otomotiv Sanayi"),
    ("Kalibrasyon Mühendisi", "Türk Havacılık ve Uzay Sanayii"), ("Lider Test Mühendisi", "STM"),
])
def test_engineering_employers_generic_titles_are_kept(title, company):
    assert match.is_relevant(J(title, "", company=company))


def test_generic_title_without_text_is_pending_until_full_text():
    j = J("Proje Mühendisi", "", company="Bilinmeyen Ltd")
    assert match.relevance(j, allow_pending=True) == (True, "pending")
    assert not match.is_relevant(j)
    j.description = "Makine Mühendisliği bölümü mezunu, AutoCAD bilen, proje takibi yapacak mühendis. " * 3
    assert match.is_relevant(j)


def test_pending_without_text_kept_only_for_engineering_families():
    assert match.keep_without_text(J("Production Engineer", ""))
    assert not match.keep_without_text(J("QA Engineer", ""))
    assert not match.keep_without_text(J("Sales Engineer", ""))


def test_title_language_when_text_is_short():
    j = match.analyze(J("CPI-26-485. Habilitando simulaciones de máquinas para la industria", "", location="Valencia, Spain"))
    assert j.category == "dusuk" and "İspanyolca" in j.gaps
    assert match.ad_language(J("Design Engineer for the automotive industry", "")) == "unknown"


def test_nearby_ads_get_full_text_first():
    ist = J("Makine Mühendisi", "", location="İstanbul, Türkiye")
    abroad = J("Makine Mühendisi", "", location="Munich, Germany")
    assert match.quick_rank(ist) > match.quick_rank(abroad)


def test_research_needs_strong_mechanical_signal():
    assert not match.is_relevant(J("Research Grant - project Polina", "Materials for energy; manufacturing of electrodes; thermal behaviour of cells."))
    assert not match.is_relevant(J("Research Engineer in Analytical Chemistry and Metabolomics", "Chemistry lab"))


def test_support_roles_are_capped():
    j = match.analyze(J("Product Support Specialist (3D Printing)", "Help customers with 3D printers. SolidWorks, CAD, additive manufacturing."))
    assert j.category != "dogrudan" and j.role_label == "Teknik destek / servis"


def test_title_only_jobs_are_marked():
    j = match.analyze(J("Makine Mühendisi", ""))
    assert j.category == "belirsiz"
    assert any("şartlar bilinmiyor" in r for r in j.category_reasons)
    assert any("tahmin" in r for r in j.category_reasons)


def test_title_only_senior_stays_low():
    assert match.analyze(J("Senior Mechanical Engineer", "")).category == "dusuk"


def test_location_does_not_change_category():
    body = "Bachelor's degree in Mechanical Engineering. 0-2 years." + FEA_BODY
    a = match.analyze(J("Design Engineer", body, location="İstanbul, Türkiye"))
    b = match.analyze(J("Design Engineer", body, location="Eindhoven, Netherlands"))
    assert a.category == b.category and a.loc_tier == 1 and b.loc_tier == 5


@pytest.mark.parametrize("text, mode", [
    ("This is a hybrid role, 3 days in office.", "hibrit"),
    ("Fully remote position.", "uzaktan"),
    ("On-site in our Gebze plant.", "ofiste"),
    ("Remote sensing data analysis on site", "ofiste"),
    ("Nothing about it.", "belirtilmemis"),
])
def test_work_mode(text, mode):
    assert match.parse_work_mode(J(desc=text)) == mode


def test_german_ad_is_low_with_language_gap():
    de = ("Wir suchen einen Konstrukteur für unsere Entwicklung. Sie haben ein abgeschlossenes Studium im Maschinenbau "
          "und Erfahrung mit SolidWorks und FEM. Wir bieten Ihnen eine spannende Aufgabe mit der Möglichkeit zur "
          "Weiterentwicklung bei einer der führenden Firmen und die Arbeit in einem jungen Team von der Region.")
    j = match.analyze(J("Konstrukteur Maschinenbau (m/w/d)", de, location="Stuttgart, Deutschland"))
    assert j.category == "dusuk" and "Almanca" in j.gaps


# ---------------------------------------------------------------- card fields
def test_card_fields_are_filled():
    j = match.analyze(J("Mechanical Design Engineer", "Hybrid. Bachelor's degree in Mechanical Engineering. 0-2 years. "
                        "SolidWorks, ANSYS, CATIA, GD&T, automotive supplier. You will design brackets and housings, run FEA, "
                        "prepare drawings and support prototype builds with the test team.", location="Bursa, Türkiye"))
    assert j.work_mode == "hibrit" and j.loc_label == "Sanayi şehri"
    assert {"label": "CATIA", "have": False} in j.requirements
    assert "SolidWorks" in j.matches and "CATIA" in j.gaps
    assert "Otomotiv" in j.sectors and j.category_reasons
    assert j.category == "dogrudan"


def test_research_title_that_asks_for_mechanical_engineers_keeps_weight():
    j = match.analyze(J("R&D Smart Start", "Actively participating in R&D projects and conducting engineering calculations. "
                        "Currently a 3rd-year or Master's student in the Mechanical Engineering department. Available for "
                        "a continuous internship period of at least 11 months, three days per week at our plant.",
                        **{"Seniority level": "Internship"}))
    assert j.category in ("dogrudan", "uygun") and j.is_internship


@pytest.mark.parametrize("text, level", [
    ("Degree qualified in Mechanical Engineering or building services engineering.", "lisans"),
    ("Degree, HND or equivalent qualification in mechanical engineering.", "lisans"),
    ("You should be educated to degree level or equivalent in engineering.", "lisans"),
    ("Makine mühendisliği bölümünden mezun, imalat süreçleri konusunda bilgili.", "lisans"),
    ("Graduates of relevant engineering faculties at universities.", "lisans"),
])
def test_more_education_patterns(text, level):
    assert match.parse_education(J(desc=text))["level"] == level


@pytest.mark.parametrize("text, fit", [
    ("About you: 1+ years of customer service in a technical environment.", "yakin"),
    ("Expérience : idéalement 1 an minimum dans la conception.", "yakin"),
    ("Salary is set for candidates with no prior experience.", "iyi"),
    ("Significant experience in a mechanical design engineering role.", "zor"),
    ("Erste Erfahrungen mit FEM-Simulation.", "iyi"),
])
def test_more_experience_patterns(text, fit):
    assert match.parse_experience(J("Design Engineer", text))["fit"] == fit


def test_cv_missing_keywords():
    cv = "SolidWorks and ANSYS Mechanical, static and modal FEA, technical drawing and tolerancing, FDM printing."
    j = J("Mechanical Design Engineer", "Design with CATIA V5 and SolidWorks. PFMEA, APQP and GD&T knowledge. "
          "GENEL NİTELİKLER: ANSYS experience. Contact ACME HR.", company="ACME")
    got = match.cv_missing_keywords(j, cv, {"solidworks", "ansys", "fea", "tolerans"})
    assert "CATIA" in got and "PFMEA" in got and "GD&T" in got
    assert not {"SolidWorks", "ANSYS", "GENEL", "V5", "ACME", "HR", "TEL", "KLER"} & set(got)


def test_cv_missing_splits_compound_acronyms():
    cv = "Static FEA with ANSYS; parts printed with FDM."
    j = J("Design Engineer", "Experience with FEA/CFD and FDM/SLA printing is a plus. Office in YO1 7HH, CV34 area.")
    got = match.cv_missing_keywords(j, cv)
    assert "CFD" in got and "SLA" in got
    assert not {"FEA", "FDM", "FEA/CFD", "YO1", "CV34"} & set(got)


def test_block_lists_drop_jobs():
    p = match.Profile.from_config(None, {"block_companies": ["Outlier AI"], "block_title_words": ["Satış"]})
    assert match.relevance(J("Mechanical Engineer", company="OUTLIER AI Inc."), p) == (False, "Kara liste: şirket")
    assert match.relevance(J("Satış Mühendisi"), p) == (False, "Kara liste: başlık kelimesi")
    assert match.relevance(J("Mechanical Design Engineer", company="Outliers Ltd"), p)[0]   # whole words only


def test_boost_companies_become_priority_targets():
    from radar import __main__ as pipeline
    cfg = {"companies": [{"name": "Bosch", "match": r"\bbosch\b"}], "filters": {"boost_companies": ["Kordsa"]}}
    jobs = [J(company="KORDSA Teknik Tekstil"), J(company="Bosch Türkiye"), J(company="Other")]
    pipeline.tag_companies(jobs, cfg)
    assert [j.target for j in jobs] == ["Kordsa", "Bosch", ""]
    assert {c["name"] for c in pipeline.company_rules(cfg) if c.get("priority")} == {"Kordsa"}


@pytest.mark.parametrize("title", ["Motion Control Engineer", "Mechanical Design Engineer", "Ürün Tasarım Mühendisi",
                                   "Research Assistant in Composite Structures", "PhD Position in Fatigue of Welded Joints",
                                   "Araştırma Görevlisi - Makine Mühendisliği"])
def test_design_and_research_titles_still_kept(title):
    assert match.is_relevant(J(title, FEA_BODY))


# ---------------------------------------------------------------- answer-key findings (2026-10-28)
@pytest.mark.parametrize("sentence", [
    "Applicants must have the legal right to work in the UK. We are unable to provide sponsorship for this role.",
    "Must have right to work in Ireland, we do not provide sponsorship for this role.",
    "Due to the nature of work must hold British / Dual passport or citizenship as a minimum.",
    "Location: Loughborough. Clearance: Clearable.",
])
def test_work_authorization_requirement_is_low(sentence):
    j = match.analyze(J("Mechanical Design Engineer", "Bachelor's degree in Mechanical Engineering. " + sentence + FEA_BODY,
                        location="London, UK"))
    assert j.category == "dusuk" and j.category_reasons[0].startswith("Çalışma izni")


def test_right_to_work_boilerplate_alone_is_not_low():
    j = match.analyze(J("Mechanical Design Engineer", "Bachelor's degree in Mechanical Engineering. "
                        "Applicants must have the right to work in the UK." + FEA_BODY, location="London, UK"))
    assert j.category != "dusuk"


@pytest.mark.parametrize("text, lang", [
    ("Fluency in Swedish and English (including training and communication skills).", "İsveççe"),
    ("You are business-fluent in written and spoken in German and English.", "Almanca"),
    ("Technical Support Specialist - German speaking", "Almanca"),
])
def test_required_foreign_language_is_a_gap(text, lang):
    assert lang in match.language_gaps(match._lite(text))


@pytest.mark.parametrize("text", ["Excellent English; German is a plus.", "Experience with the German market.",
                                  "Good knowledge of English. Our German office supports you.",
                                  "We also value fluency in Danish or other Scandinavian language.",
                                  "If Swedish is not your native language, Chalmers offers Swedish courses."])
def test_optional_or_unrelated_language_mentions_are_not_gaps(text):
    assert match.language_gaps(match._lite(text)) == []


def test_spelled_out_years_are_parsed():
    exp = match.parse_experience(J(desc="The role suits someone with around three to five years' experience in design."))
    assert (exp["min"], exp["max"]) == (3, 5)


def test_masters_plus_proven_experience_is_low():
    j = match.analyze(J("Fatigue Stress Engineer", "Master's degree required in Mechanical Engineering. "
                        "Proven experience in fatigue and damage tolerance analysis." + FEA_BODY))
    assert j.category == "dusuk"


@pytest.mark.parametrize("title, desc", [
    ("Product Designer", "We build mobile and web applications. Conduct user research and usability testing, "
                         "create user flows, wireframes and prototypes in Figma."),
    ("Back-End Engineer", "Design scalable cloud services in Go." + FEA_BODY),
    ("Bio-informatic engineer W/M", "Genomics pipelines." + FEA_BODY),
    ("Graduate Engineer (Bridge & Structures)", "Are you graduating in Civil/Structural Engineering this summer?"),
])
def test_other_fields_are_dropped(title, desc):
    assert not match.is_relevant(J(title, desc))


def test_mechanical_product_designer_is_kept():
    assert match.is_relevant(J("Product Designer", "Design plastic and sheet metal parts in SolidWorks, run FEA, "
                                                   "support injection mould tooling and prototype testing."))


def test_drafting_job_is_at_most_uygun():
    j = match.analyze(J("Teknik Ressam", "SolidWorks ile üretim çizimleri, talaşlı imalat, ölçülendirme ve tolerans. "
                        "Yeni mezun adaylar değerlendirilir." + FEA_BODY))
    assert j.category == "uygun"


def test_special_quota_posting_is_low():
    j = match.analyze(J("Makine Mühendisi (Engelli)", "Makine Mühendisliği mezunu. Engel durumunuzun %40'ın üzerinde olması gerekmektedir." + FEA_BODY))
    assert j.category == "dusuk"


def test_work_permit_tag_abroad_only():
    assert match.analyze(J("Mechanical Design Engineer", FEA_BODY, "Istanbul, Türkiye")).permit == ""
    assert match.analyze(J("Mechanical Design Engineer", FEA_BODY, "Manchester, United Kingdom")).permit == "gerekli"
    help_ = FEA_BODY + " We offer relocation support and visa sponsorship is available."
    assert match.analyze(J("Mechanical Design Engineer", help_, "Munich, Germany")).permit == "sponsor"


def test_apply_kind_from_url():
    assert match.apply_kind("https://jobs.smartrecruiters.com/BoschGroup/744000160816178") == "kolay"
    assert match.apply_kind("https://armstrongfluidtechnology.bamboohr.com/careers/1114") == "kolay"
    assert match.apply_kind("https://globalhr.wd5.myworkdayjobs.com/en-US/x/job/y") == "hesap"
    assert match.apply_kind("https://www.linkedin.com/jobs/view/1/") == ""


def test_undergrad_only_posting_is_dropped():
    only_ug = J("Mechanical Design Intern", "We are looking for students in their 3rd or 4th year of undergraduate studies. " + FEA_BODY)
    assert match.relevance(only_ug)[0] is False
    tr = J("Makine Mühendisi Stajyeri", "3. ve 4. sınıf öğrencileri başvurabilir. " + FEA_BODY)
    assert match.relevance(tr)[0] is False
    msc_ok = J("Mechanical Design Intern", "Open to final year undergraduate or master's students. " + FEA_BODY)
    assert match.relevance(msc_ok)[0] is True
    experience = J("Mechanical Design Engineer", "3-4 yıl deneyim, 4 yıllık lisans mezunu. " + FEA_BODY)
    assert match.relevance(experience)[0] is True


@pytest.mark.parametrize("title, level", [("New Graduates 2027: Manufacturing Manager (Gebze)", "yeni_mezun"),
                                          ("Management Trainee - Plant Manager Track", "yeni_mezun"),
                                          ("Manufacturing Manager", "kidemli"),
                                          ("Graduate Program Manager", "kidemli")])
def test_a_new_graduate_intake_named_manager_is_not_a_senior_role(title, level):
    from radar import match
    from radar.models import Job

    job = Job(source="x", native_id="1", title=title, company="c", location="İstanbul", url="")
    assert match.parse_experience(job)["level"] == level


@pytest.mark.parametrize("title, keep", [("Civil Structural Engineer", False), ("Structural Analysis Engineer", True),
                                         ("Civil / Mechanical Engineer", True)])
def test_civil_structural_is_not_mechanical(title, keep):
    from radar import match
    from radar.models import Job

    job = Job(source="x", native_id="1", title=title, company="c", location="İstanbul", url="",
              description="Structural analysis with FEA. A degree in civil engineering or a related field. " * 5)
    assert match.relevance(job)[0] is keep


@pytest.mark.parametrize("years, category", [("1+", "uygun"), ("2+", "uygun"), ("3+", "stretch")])
def test_one_or_two_years_counts_as_suitable(years, category):
    from radar import match
    from radar.models import Job

    job = Job(source="x", native_id="1", title="Mechanical Design Engineer", company="c", location="İstanbul, Türkiye", url="",
              description=f"Mechanical engineering degree. SolidWorks and ANSYS finite element analysis. {years} years of experience. " * 4)
    assert match.analyze(job).category == category


def test_fluent_english_is_not_the_cfd_solver():
    import re
    from radar import match
    rx = match.SKILLS["cfd"][1]
    for text in ("fluent in english and german", "you are fluent, written and spoken", "ansys is a plus. fluent english required",
                 "ansys knowledge and fluent english"):
        assert not re.search(rx, text), text
    for text in ("experience with ansys fluent", "ansys (fluent) or openfoam", "fluent/cfx bilgisi", "cfd analizi", "star-ccm+"):
        assert re.search(rx, text), text


def test_civil_aerospace_is_not_civil_engineering_and_fluent_after_ansys_is_english():
    import re
    from radar import match
    assert not re.search(match.CIVIL_TITLE, "design engineer, civil aerospace")
    assert re.search(match.CIVIL_TITLE, "civil structural engineer")
    assert not re.search(match.SKILLS["cfd"][1], "ansys, fluent english required")
    assert re.search(match.SKILLS["cfd"][1], "ansys fluent experience")
