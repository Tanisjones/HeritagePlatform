"""Curriculum-standard catalog — Spain, LOMLOE (enseñanzas mínimas de la ESO).

Source: Real Decreto 217/2022, de 29 de marzo (BOE-A-2022-4975), which sets
the State-wide minimum teachings that every autonomous community (Catalonia's
Decret 175/2022 included) builds on:

- Anexo I — the 8 key competences of the "Perfil de salida".
- Anexo II — specific competences of the subjects most used in heritage
  education: Geografía e Historia, and Educación Plástica, Visual y
  Audiovisual (only the competence about cultural heritage).

The descriptions are PARAPHRASED and shortened for the plan editor's picker,
not the official wording: check the BOE text before citing them in official
programming documents. A Catalan catalog (Decret 175/2022, "Ciències
socials: geografia i història") can be added as another data module once a
teacher sources it; the codes here would stay valid as the common core.

Code convention:
  <key competence acronym>              e.g. CCEC
  <AREA>.CE.<n>   specific competence   e.g. GH.CE.7
  <AREA>.SB.<block>  basic knowledge block   e.g. GH.SB.B
"""

COUNTRY = "ES"
FRAMEWORK = "LOMLOE"

_KEY = {"CCL", "CP", "STEM", "CD", "CPSAA", "CC", "CE", "CCEC"}


def grade_for(code):
    return "ESO y Bachillerato" if code in _KEY else "ESO"


# (code, subject, description)
STANDARDS = [
    # ── Competencias clave (Perfil de salida, Anexo I) ──────────────────────
    ("CCL", "Competencias clave",
     "Competencia en comunicación lingüística: comprender, interpretar y producir textos orales, escritos y "
     "multimodales con coherencia, adecuación y actitud crítica ante la información."),
    ("CP", "Competencias clave",
     "Competencia plurilingüe: usar distintas lenguas de forma apropiada y valorar la diversidad lingüística "
     "y cultural como riqueza."),
    ("STEM", "Competencias clave",
     "Competencia matemática y en ciencia, tecnología e ingeniería: aplicar el pensamiento científico y "
     "matemático para observar, medir, interpretar datos y explicar el mundo."),
    ("CD", "Competencias clave",
     "Competencia digital: buscar, crear y compartir información y contenidos digitales de forma segura, "
     "responsable y crítica."),
    ("CPSAA", "Competencias clave",
     "Competencia personal, social y de aprender a aprender: reflexionar sobre uno mismo, colaborar con otras "
     "personas y gestionar el propio aprendizaje."),
    ("CC", "Competencias clave",
     "Competencia ciudadana: participar de forma responsable en la vida social y cívica, con conocimiento "
     "de las estructuras sociales, el compromiso con la sostenibilidad y los valores democráticos."),
    ("CE", "Competencias clave",
     "Competencia emprendedora: idear y llevar a cabo proyectos con valor para la comunidad, con iniciativa, "
     "creatividad y trabajo en equipo."),
    ("CCEC", "Competencias clave",
     "Competencia en conciencia y expresión culturales: conocer, comprender y valorar el patrimonio cultural "
     "y artístico propio y ajeno, y expresarse de forma creativa a través de distintos lenguajes."),

    # ── Geografía e Historia — competencias específicas (Anexo II) ─────────
    ("GH.CE.1", "Geografía e Historia",
     "Buscar, seleccionar y organizar información sobre temas del presente y del pasado, contrastando "
     "fuentes y valorando su fiabilidad, para elaborar conocimiento propio."),
    ("GH.CE.2", "Geografía e Historia",
     "Indagar y argumentar sobre problemas geográficos, históricos y sociales, y elaborar productos propios "
     "que comuniquen las conclusiones."),
    ("GH.CE.3", "Geografía e Historia",
     "Conocer los principales desafíos a los que se han enfrentado las sociedades a lo largo del tiempo y "
     "las respuestas que les han dado, relacionando pasado y presente."),
    ("GH.CE.4", "Geografía e Historia",
     "Identificar y analizar los elementos del paisaje natural, rural y urbano y su transformación por la "
     "acción humana, valorando su conservación."),
    ("GH.CE.5", "Geografía e Historia",
     "Analizar críticamente la construcción histórica de los sistemas democráticos y de los derechos, para "
     "favorecer una ciudadanía activa."),
    ("GH.CE.6", "Geografía e Historia",
     "Comprender los procesos geográficos, históricos y culturales que han conformado la realidad "
     "multicultural actual, valorando la diversidad."),
    ("GH.CE.7", "Geografía e Historia",
     "Identificar los fundamentos de las identidades propias y ajenas a través del conocimiento y la puesta "
     "en valor del patrimonio material e inmaterial, como legado común que hay que conservar."),
    ("GH.CE.8", "Geografía e Historia",
     "Tomar conciencia de los cambios demográficos y de las formas de vida a lo largo del tiempo, y de su "
     "relación con el entorno y la sostenibilidad."),
    ("GH.CE.9", "Geografía e Historia",
     "Conocer y valorar la contribución de las instituciones y de la cooperación a la seguridad, la paz y "
     "la convivencia."),

    # ── Geografía e Historia — bloques de saberes básicos ──────────────────
    ("GH.SB.A", "Geografía e Historia",
     "Saberes básicos A, «Retos del mundo actual»: problemas del presente (sostenibilidad, desigualdad, "
     "globalización) y su análisis con métodos geográficos e históricos."),
    ("GH.SB.B", "Geografía e Historia",
     "Saberes básicos B, «Sociedades y territorios»: métodos de la historia y de la geografía (fuentes, "
     "cronología, cartografía) y estudio de las sociedades del pasado y de su patrimonio."),
    ("GH.SB.C", "Geografía e Historia",
     "Saberes básicos C, «Compromiso cívico»: participación, convivencia, identidad y cuidado del patrimonio "
     "como bien común."),

    # ── Educación Plástica, Visual y Audiovisual ───────────────────────────
    ("EPVA.CE.1", "Educación Plástica, Visual y Audiovisual",
     "Comprender la importancia de distintas manifestaciones culturales y artísticas en el desarrollo humano, "
     "mostrando interés por el patrimonio como parte de la propia cultura."),
]
