"""Shared educational content for Tarragona (EducationalResource + LessonPlan).

Consumed by ``manage.py seed_education tarragona`` (alias: ``seed_learning_units``).
Content reuses the seeded Tarragona heritage items (see data/cities/tarragona.py).
Rich text uses only the tags allowed by apps/education/sanitize.py.

LESSON_PLANS are the city's five published learning units (V3 Fase 4 · B8) for
adult groups (university students, teacher training, adult visitor groups),
each with a hook → explore → explain → field task → quiz → reflect arc.

Curriculum: lesson plans align via free-text ``curriculum_alignment`` (LOMLOE)
and reference LOMLOE codes (key competences ``CCEC``/``CC``, Geografía e
Historia specific competence ``GH.CE.7``) in ``standard_codes``. Those bind only
once a Spanish (country ES) CurriculumStandard catalog with the same codes is
seeded; until then the seeder warns and skips them.

Accuracy rule: every factual statement in instructions, quiz prompts, answers
and feedback is taken from the description of the bound heritage items/routes
in data/cities/tarragona.py (or from RESOURCES above). Each quiz question
carries a comment naming the item it is checked against. Don't add outside facts.
"""

CITY_SLUG = "tarragona"

RESOURCES = [
    {
        "title": "Tárraco: capital romana y Patrimonio de la Humanidad",
        "type": "articulo",
        "category": "historia",
        "description": (
            "Introducción a la Tarragona romana —Tárraco— y a los monumentos que le "
            "valieron la declaración de la UNESCO en el año 2000."
        ),
        "content": (
            "<h2>La capital de la Hispania Citerior</h2>"
            "<p><strong>Tárraco</strong> fue una de las ciudades más importantes de la "
            "Hispania romana y capital de la provincia <em>Hispania Citerior "
            "Tarraconensis</em>. Su conjunto arqueológico es "
            "<strong>Patrimonio de la Humanidad</strong> por la UNESCO desde el año 2000.</p>"
            "<h2>Un paseo por la ciudad antigua</h2>"
            "<ul>"
            "<li>Las <strong>murallas</strong>, el tramo romano más antiguo fuera de Italia.</li>"
            "<li>El <strong>anfiteatro</strong> junto al mar, para combates de gladiadores.</li>"
            "<li>El <strong>circo</strong>, para carreras de carros, con 30.000 espectadores.</li>"
            "<li>El <strong>acueducto de les Ferreres</strong>, el «Pont del Diable».</li>"
            "</ul>"
            "<blockquote>Caminar por Tarragona es caminar sobre veinte siglos de historia.</blockquote>"
        ),
        "related_items": [
            "Murallas Romanas de Tarragona",
            "Anfiteatro Romano de Tarragona",
            "Circo Romano de Tarragona",
            "Acueducto de les Ferreres (Pont del Diable)",
        ],
    },
    {
        "title": "Los castells: torres humanas, Patrimonio Inmaterial",
        "type": "articulo",
        "category": "tradiciones",
        "description": (
            "Qué son los castells, cómo se construyen y por qué la UNESCO los reconoció "
            "como Patrimonio Cultural Inmaterial de la Humanidad."
        ),
        "content": (
            "<h2>Fuerza, equilibrio, valor y seny</h2>"
            "<p>Los <strong>castells</strong> son torres humanas construidas por "
            "<em>colles castelleres</em>. En 2010 la UNESCO los declaró "
            "<strong>Patrimonio Cultural Inmaterial de la Humanidad</strong>.</p>"
            "<h2>Anatomía de una torre</h2>"
            "<p>Cada castell tiene una <em>pinya</em> (la base que sostiene y protege), un "
            "<em>tronc</em> (el cuerpo de la torre) y culmina cuando el "
            "<strong>enxaneta</strong> —normalmente un niño o niña— corona la torre y "
            "levanta la mano al ritmo de la <em>gralla</em>.</p>"
            "<h2>Un valor colectivo</h2>"
            "<p>El lema casteller resume una ética: <strong>fuerza, equilibrio, valor y "
            "seny</strong> (sentido común). Nadie hace un castell solo.</p>"
        ),
        "related_items": [
            "Castells (Torres Humanas)",
            "Fiestas de Santa Tecla",
        ],
    },
    {
        "title": "La cocina del Camp de Tarragona: calçots y romesco",
        "type": "guia-didactica",
        "category": "gastronomia",
        "description": (
            "Una guía sobre la calçotada y la salsa romesco como patrimonio "
            "gastronómico y ritual social del Camp de Tarragona."
        ),
        "content": (
            "<h2>Un ritual de invierno</h2>"
            "<p>La <strong>calçotada</strong> es una comida tradicional de invierno del "
            "Camp de Tarragona. Los <em>calçots</em> (cebollas tiernas) se asan a la "
            "brasa y se comen con las manos, mojados en <strong>salsa romesco</strong>.</p>"
            "<h2>El romesco, receta de familia</h2>"
            "<p>El romesco se elabora con ñoras, tomate, ajo, almendras y avellanas "
            "tostadas, aceite y pan. Cada familia guarda su versión, transmitida de "
            "generación en generación.</p>"
            "<h2>Actividad sugerida</h2>"
            "<p>Pide a los estudiantes que entrevisten a un familiar sobre una receta "
            "tradicional y la compartan en clase, comparando ingredientes y ocasiones.</p>"
        ),
        "related_items": [
            "Calçotada",
            "Salsa Romesco",
            "Barrio del Serrallo",
        ],
    },
]


_LICENSE = "CC-BY-4.0"
_RES_TARRACO = "Tárraco: capital romana y Patrimonio de la Humanidad"
_RES_CASTELLS = "Los castells: torres humanas, Patrimonio Inmaterial"

LESSON_PLANS = [
    # ── 1 · La ciudad romana ────────────────────────────────────────────────
    {
        "title": "Un día en Tárraco: la vida en una ciudad romana",
        "key": "tarragona:un-dia-en-tarraco",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Estudiantes universitarios y docentes en formación recorren la Ruta de la "
            "Tárraco Romana, relacionan cada monumento con una función de la vida "
            "urbana y elaboran una miniguía para visitantes de la ciudad antigua."
        ),
        "objectives": [
            "Situar Tárraco como capital de la provincia Hispania Citerior y conjunto Patrimonio de la Humanidad.",
            "Relacionar murallas, circo y anfiteatro con una función de la vida urbana romana.",
            "Reconocer en la Catedral y en el anfiteatro la superposición de épocas.",
            "Elaborar una miniguía de tres lugares para un visitante adulto.",
        ],
        "subject": "Geografía e Historia / Didáctica de las Ciencias Sociales",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "inquiry",
        "estimated_total_minutes": 240,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Geografía e Historia (LOMLOE) — el mundo clásico: Roma y su legado en "
            "Hispania; conocimiento y puesta en valor del patrimonio (competencia "
            "específica 7); competencia en conciencia y expresión culturales (CCEC)."
        ),
        "standard_codes": ["GH.CE.7", "CCEC"],
        "route_title": "Ruta de la Tárraco Romana",
        "activities": [
            {
                "title": "¿Qué necesitaba una ciudad romana?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Proyecta una imagen del <strong>anfiteatro</strong> junto al mar y "
                    "pregunta: ¿para qué servía este lugar? ¿Qué otros espacios necesitaba "
                    "una ciudad romana para funcionar? Recoge las hipótesis en la pizarra.</p>"
                ),
                "materials": "Imagen del anfiteatro.",
                "heritage_item_title": "Anfiteatro Romano de Tarragona",
            },
            {
                "title": "Tárraco, capital romana",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee el recurso <em>«Tárraco: capital romana»</em> y la ficha de las "
                    "<strong>Murallas Romanas</strong>: el tramo de muralla romana más antiguo "
                    "fuera de Italia, iniciado en el siglo II a.C., que delimitaba la parte alta "
                    "de la ciudad, centro político y religioso de la provincia Hispania "
                    "Citerior. Explica qué significa que el conjunto arqueológico de Tárraco "
                    "sea Patrimonio de la Humanidad por la UNESCO desde el año 2000.</p>"
                ),
                "materials": "Recurso 'Tárraco: capital romana' (biblioteca de la plataforma).",
                "heritage_item_title": "Murallas Romanas de Tarragona",
                "resource_title": _RES_TARRACO,
            },
            {
                "title": "Cada monumento, una función",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Con las fichas de las paradas de la <strong>«Ruta de la Tárraco "
                    "Romana»</strong>, completa en parejas una tabla con tres columnas: "
                    "monumento, época y función.</p>"
                    "<ul>"
                    "<li><strong>Murallas</strong>: delimitaban la parte alta de la ciudad.</li>"
                    "<li><strong>Circo</strong> (siglo I d.C.): carreras de carros, para unos "
                    "30.000 espectadores.</li>"
                    "<li><strong>Anfiteatro</strong> (siglo II d.C.): combates de gladiadores y "
                    "ejecuciones.</li>"
                    "<li><strong>Catedral</strong> (siglos XII-XIV): construida sobre el antiguo "
                    "templo romano de culto imperial.</li>"
                    "</ul>"
                ),
                "materials": "Tabla monumento–época–función.",
                "heritage_item_title": "Circo Romano de Tarragona",
            },
            {
                "title": "Trabajo de campo: la Ruta de la Tárraco Romana",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 130,
                "instructions": (
                    "<p>Recorre a pie la <strong>«Ruta de la Tárraco Romana»</strong> (unos "
                    "2,5 km): murallas, circo, anfiteatro y catedral. En cada parada:</p>"
                    "<ol>"
                    "<li><strong>Busca una evidencia física</strong> de lo que dice su ficha: "
                    "las torres del Passeig Arqueològic (como la de Minerva o la del "
                    "Cabiscol), las bóvedas subterráneas del circo, los restos de la basílica "
                    "visigoda y la iglesia románica sobre la arena del anfiteatro, el "
                    "claustro de la catedral con sus capiteles esculpidos.</li>"
                    "<li><strong>Fotografíala</strong> con una referencia de escala (una "
                    "persona o un objeto conocido) y anota dónde la tomaste.</li>"
                    "<li><strong>Escribe</strong> una frase que explique a un visitante para "
                    "qué servía el lugar.</li>"
                    "</ol>"
                    "<p><strong>Seguridad y respeto:</strong> el casco antiguo tiene calles "
                    "empedradas y algunas pendientes, y ciertos yacimientos tienen accesos "
                    "irregulares; el recorrido no está adaptado para silla de ruedas, así que "
                    "planifica alternativas si alguien del grupo las necesita. No te subas a "
                    "los restos arqueológicos y consulta antes horarios y condiciones de "
                    "acceso de cada monumento.</p>"
                ),
                "materials": (
                    "Calzado cómodo con buena suela, agua, gorra, cuaderno de campo, móvil o "
                    "cámara con batería cargada."
                ),
                "bind_route": True,
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde individualmente a partir de las fichas de la ruta.</p>",
                "materials": "",
                "questions": [
                    # Murallas Romanas de Tarragona
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué distingue a las Murallas Romanas de Tarragona según su ficha?",
                        "choices": [
                            {"id": "a", "text": "Son el tramo de muralla romana más antiguo fuera de Italia.", "correct": True},
                            {"id": "b", "text": "Se levantaron en el siglo XVIII.", "correct": False},
                            {"id": "c", "text": "Rodeaban el barrio marinero del Serrallo.", "correct": False},
                            {"id": "d", "text": "Se construyeron sobre un templo de culto imperial.", "correct": False},
                        ],
                        "feedback": "La ficha de las Murallas Romanas de Tarragona las presenta como el tramo de muralla romana más antiguo fuera de Italia, iniciado en el siglo II a.C.",
                        "points": 1,
                    },
                    # Anfiteatro Romano de Tarragona
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué se celebraba o se conserva en el Anfiteatro Romano de Tarragona? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Combates de gladiadores.", "correct": True},
                            {"id": "b", "text": "Ejecuciones.", "correct": True},
                            {"id": "c", "text": "Restos de una basílica visigoda y una iglesia románica sobre la arena.", "correct": True},
                            {"id": "d", "text": "Carreras de carros.", "correct": False},
                        ],
                        "feedback": "La ficha del Anfiteatro recoge los combates de gladiadores, las ejecuciones y los restos visigodos y románicos; las carreras de carros se celebraban en el circo.",
                        "points": 1,
                    },
                    # Circo Romano de Tarragona
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Qué espectáculo se celebraba en el Circo Romano de Tarragona? Responde con tres palabras.",
                        "correct_response": "carreras de carros",
                        "feedback": "La ficha del Circo Romano indica que allí se celebraban carreras de carros, con capacidad para unos 30.000 espectadores.",
                        "points": 1,
                    },
                    # Circo Romano de Tarragona
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué estructura conectaba el circo con el foro provincial?",
                        "choices": [
                            {"id": "a", "text": "La Torre del Pretori.", "correct": True},
                            {"id": "b", "text": "La torre de Minerva.", "correct": False},
                            {"id": "c", "text": "El Portal del Roser.", "correct": False},
                            {"id": "d", "text": "El Balcó del Mediterrani.", "correct": False},
                        ],
                        "feedback": "Según la ficha del Circo Romano, la Torre del Pretori lo conectaba con el foro provincial.",
                        "points": 1,
                    },
                    # Catedral de Santa María de Tarragona
                    {
                        "question_type": "true_false",
                        "prompt": "La Catedral de Santa María de Tarragona se construyó sobre el antiguo templo romano de culto imperial.",
                        "correct_response": "true",
                        "feedback": "La ficha de la Catedral indica que se construyó entre los siglos XII y XIV sobre el antiguo templo romano de culto imperial.",
                        "points": 1,
                    },
                    # Anfiteatro Romano de Tarragona
                    {
                        "question_type": "true_false",
                        "prompt": "El conjunto arqueológico de Tárraco es Patrimonio de la Humanidad por la UNESCO desde el año 2010.",
                        "correct_response": "false",
                        "feedback": "La ficha del Anfiteatro indica que el conjunto arqueológico de Tárraco es Patrimonio de la Humanidad desde el año 2000.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Miniguía y puesta en común",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>En parejas, elabora una miniguía de una página que recomiende tres "
                    "lugares de la ruta a un visitante adulto, con la foto y la frase de cada "
                    "parada. Varias parejas la presentan. Cierra: ¿por qué merece la pena "
                    "conservar estos restos? ¿Qué cambia al ver una iglesia románica sobre la "
                    "arena de un anfiteatro romano?</p>"
                ),
                "materials": "Fotos y notas del trabajo de campo.",
            },
        ],
    },
    # ── 2 · Castells ─────────────────────────────────────────────────────────
    {
        "title": "Fuerza, equilibrio y seny: los castells como patrimonio vivo",
        "key": "tarragona:castells",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Un grupo de personas adultas analiza los castells como Patrimonio Cultural "
            "Inmaterial de la Humanidad, observa una actuación o un ensayo de una colla "
            "y relaciona la cultura castellera con el trabajo cooperativo."
        ),
        "objectives": [
            "Explicar qué son los castells y cuándo los reconoció la UNESCO.",
            "Identificar las partes de un castell y el papel de la música.",
            "Describir la cultura castellera más allá de la torre: ensayos, colles y valores.",
            "Relacionar el lema casteller con la cooperación en la vida profesional y comunitaria.",
        ],
        "subject": "Educación en Valores Cívicos y Éticos / Patrimonio inmaterial",
        "grade_level": "Personas adultas (grupo de visitantes)",
        "audience": "teacher",
        "pedagogical_approach": "collaborative",
        "estimated_total_minutes": 210,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "LOMLOE — competencia ciudadana (CC: convivencia y cooperación) y "
            "competencia en conciencia y expresión culturales (CCEC: patrimonio "
            "cultural inmaterial de Cataluña)."
        ),
        "standard_codes": ["CC", "CCEC"],
        "activities": [
            {
                "title": "Una torre de personas",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 10,
                "instructions": (
                    "<p>Muestra una imagen de un <strong>castell</strong> y pregunta: ¿cómo "
                    "crees que se sostiene? ¿Qué pasaría si una sola persona fallara? ¿En qué "
                    "situaciones de tu vida dependes así de los demás?</p>"
                ),
                "materials": "Imagen de un castell.",
                "heritage_item_title": "Castells (Torres Humanas)",
            },
            {
                "title": "Anatomía de un castell",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee el recurso <em>«Los castells»</em> y la ficha de los "
                    "<strong>Castells (Torres Humanas)</strong>. Identifica con el grupo la "
                    "<em>pinya</em> (la base que sostiene y protege), el <em>tronc</em> (el "
                    "cuerpo de la torre) y el <strong>enxaneta</strong>, que corona la torre "
                    "al son de la <em>gralla</em>. Comenta el lema: fuerza, equilibrio, valor "
                    "y seny.</p>"
                ),
                "materials": "Recurso 'Los castells: torres humanas'.",
                "heritage_item_title": "Castells (Torres Humanas)",
                "resource_title": _RES_CASTELLS,
            },
            {
                "title": "Más allá de la torre: la cultura castellera",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 20,
                "instructions": (
                    "<p>Lee la ficha de <strong>Els Xiquets - Cultura Castellera</strong>: la "
                    "cultura castellera abarca los ensayos semanales, la organización de las "
                    "colles, el papel de la gralla y el timbal, y los valores de esfuerzo, "
                    "equilibrio y cooperación. Relaciónalo con la ficha de las "
                    "<strong>Fiestas de Santa Tecla</strong>, que incluyen actuaciones "
                    "castelleras en la Plaça de la Font.</p>"
                    "<p>Prepara con el grupo una ficha de observación para el trabajo de campo.</p>"
                ),
                "materials": "Fichas de la cultura castellera y de Santa Tecla; plantilla de observación.",
                "heritage_item_title": "Els Xiquets - Cultura Castellera",
            },
            {
                "title": "Trabajo de campo: observar una actuación o un ensayo",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 105,
                "instructions": (
                    "<p>Asiste a una actuación castellera (por ejemplo, durante las Fiestas de "
                    "Santa Tecla en la Plaça de la Font) o, si una colla lo permite, a uno de "
                    "sus ensayos. Con la ficha de observación:</p>"
                    "<ol>"
                    "<li><strong>Identifica</strong> la pinya, el tronc y el momento en que el "
                    "enxaneta corona la torre.</li>"
                    "<li><strong>Registra</strong> cuándo suenan la gralla y el timbal y qué "
                    "ocurre en la torre en ese momento.</li>"
                    "<li><strong>Dibuja</strong> un esquema del castell y anota cómo se "
                    "coordinan las personas (gestos, voces, silencios).</li>"
                    "<li><strong>Fotografía</strong> desde fuera del espacio de la colla.</li>"
                    "</ol>"
                    "<p><strong>Seguridad y respeto:</strong> no entres en la pinya salvo que la "
                    "colla te invite y te indique cómo hacerlo; sigue siempre las indicaciones "
                    "de la organización, no uses flash mientras se levanta la torre y, en una "
                    "plaza llena, acuerda un punto de reencuentro con el grupo.</p>"
                ),
                "materials": "Ficha de observación, lápiz, móvil o cámara, ropa cómoda.",
                "heritage_item_title": "Els Xiquets - Cultura Castellera",
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas y del recurso sobre los castells.</p>",
                "materials": "",
                "questions": [
                    # Castells (Torres Humanas)
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Cómo se llama la persona que corona el castell? Responde con una palabra.",
                        "correct_response": "enxaneta",
                        "feedback": "La ficha de los Castells indica que la torre culmina cuando el enxaneta la corona.",
                        "points": 1,
                    },
                    # Castells (Torres Humanas)
                    {
                        "question_type": "single_choice",
                        "prompt": "¿En qué año declaró la UNESCO los castells Patrimonio Cultural Inmaterial de la Humanidad?",
                        "choices": [
                            {"id": "a", "text": "2010.", "correct": True},
                            {"id": "b", "text": "2000.", "correct": False},
                            {"id": "c", "text": "1915.", "correct": False},
                            {"id": "d", "text": "1534.", "correct": False},
                        ],
                        "feedback": "La ficha de los Castells recoge su declaración por la UNESCO en 2010.",
                        "points": 1,
                    },
                    # Recurso «Los castells: torres humanas, Patrimonio Inmaterial»
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué parte del castell es la base que sostiene y protege la torre?",
                        "choices": [
                            {"id": "a", "text": "La pinya.", "correct": True},
                            {"id": "b", "text": "El tronc.", "correct": False},
                            {"id": "c", "text": "El enxaneta.", "correct": False},
                            {"id": "d", "text": "La gralla.", "correct": False},
                        ],
                        "feedback": "El recurso «Los castells» define la pinya como la base que sostiene y protege la torre.",
                        "points": 1,
                    },
                    # Els Xiquets - Cultura Castellera
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué abarca la cultura castellera además de la torre, según su ficha? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Los ensayos semanales.", "correct": True},
                            {"id": "b", "text": "La organización de las colles.", "correct": True},
                            {"id": "c", "text": "El papel de la gralla y el timbal.", "correct": True},
                            {"id": "d", "text": "Las carretillas de fuego del correfoc.", "correct": False},
                        ],
                        "feedback": "La ficha de Els Xiquets - Cultura Castellera menciona los ensayos semanales, la organización de las colles y el papel de la gralla y el timbal.",
                        "points": 1,
                    },
                    # Fiestas de Santa Tecla
                    {
                        "question_type": "true_false",
                        "prompt": "Las Fiestas de Santa Tecla incluyen actuaciones castelleras en la Plaça de la Font.",
                        "correct_response": "true",
                        "feedback": "La ficha de las Fiestas de Santa Tecla incluye las actuaciones castelleras en la Plaça de la Font.",
                        "points": 1,
                    },
                    # Castells (Torres Humanas)
                    {
                        "question_type": "true_false",
                        "prompt": "Los castells se levantan en silencio, sin acompañamiento musical.",
                        "correct_response": "false",
                        "feedback": "Según la ficha de los Castells, se levantan al son de la gralla.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Lo que aprendemos de una torre humana",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 35,
                "instructions": (
                    "<p>Comparte lo observado y discute en equipos: ¿por qué la base es tan "
                    "importante como la cima? ¿Qué papel tiene la música en la coordinación? "
                    "Cada equipo escribe una frase que conecte el lema «fuerza, equilibrio, "
                    "valor y seny» con su trabajo o su comunidad.</p>"
                ),
                "materials": "Fichas de observación; cartulinas.",
            },
        ],
    },
    # ── 3 · Foro Provincial y Part Alta ─────────────────────────────────────
    {
        "title": "Una ciudad en capas: el Foro Provincial y la Part Alta de Tarragona",
        "key": "tarragona:ciudad-en-capas",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Estudiantes universitarios recorren la Ruta del Foro Provincial y la Part "
            "Alta para leer la ciudad como una superposición de capas —romana, "
            "medieval, moderna y contemporánea— y construyen una línea del tiempo a "
            "partir de lo observado."
        ),
        "objectives": [
            "Explicar la función del Foro Provincial como sede de la administración de la provincia Hispania Citerior Tarraconensis.",
            "Reconocer la reutilización de estructuras romanas en la ciudad medieval (Pretorio, Catedral).",
            "Ordenar en una línea del tiempo los seis hitos de la ruta a partir de sus fichas.",
            "Valorar el papel de los museos en la interpretación de la ciudad antigua.",
        ],
        "subject": "Historia / Patrimonio urbano",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "constructivist",
        "estimated_total_minutes": 235,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Geografía e Historia (LOMLOE) — Roma y la Hispania romana, la ciudad "
            "medieval y la conservación del patrimonio (competencia específica 7); "
            "competencia en conciencia y expresión culturales (CCEC)."
        ),
        "standard_codes": ["GH.CE.7", "CCEC"],
        "route_title": "Ruta del Foro Provincial y la Part Alta",
        "activities": [
            {
                "title": "¿Qué había aquí antes?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Muestra una imagen de la <strong>Catedral de Santa María</strong> y "
                    "cuenta que se construyó entre los siglos XII y XIV sobre el antiguo templo "
                    "romano de culto imperial. Pregunta: ¿por qué una ciudad construye encima "
                    "de sí misma? ¿Qué capas esperas encontrar en la Part Alta?</p>"
                ),
                "materials": "Imagen de la catedral.",
                "heritage_item_title": "Catedral de Santa María de Tarragona",
            },
            {
                "title": "El Foro Provincial: gobernar la mayor provincia",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee la ficha del <strong>Foro Provincial de Tárraco</strong>: un gran "
                    "complejo monumental de los siglos I-II d.C. desde el que se administraba "
                    "la provincia Hispania Citerior Tarraconensis, la mayor del Imperio "
                    "Romano. Ocupaba la parte alta de la ciudad e integraba el recinto de culto "
                    "imperial, la plaza de representación y el circo; sus restos afloran hoy "
                    "entre el trazado medieval de la Part Alta.</p>"
                    "<p>Dibuja un esquema de los tres espacios del foro y sitúa el Pretorio, "
                    "que conectaba el recinto de culto con la plaza de representación y el "
                    "circo. Formula una hipótesis: ¿en qué parte del esquema quedaría la "
                    "Catedral, construida sobre el antiguo templo romano de culto imperial?</p>"
                ),
                "materials": "Ficha del foro; papel y lápiz.",
                "heritage_item_title": "Foro Provincial de Tárraco",
            },
            {
                "title": "Torres, casas nobles y puertas",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Presenta las otras paradas de la ruta y su capa principal:</p>"
                    "<ul>"
                    "<li><strong>Pretorio</strong>: torre romana del siglo I d.C. que articulaba "
                    "el foro provincial, reconvertida en residencia real medieval —de ahí el "
                    "nombre de «Castell del Rei»—; hoy alberga parte del Museo de Historia.</li>"
                    "<li><strong>Casa Castellarnau</strong>: casa señorial gótica del siglo XV, "
                    "con patio noble, artesonados y mobiliario de los siglos XVIII y XIX; hoy "
                    "sala del Museo de Historia.</li>"
                    # REVISAR: datación «siglo XVIII» del Portal del Roser (ver data/cities/tarragona.py).
                    "<li><strong>Portal del Roser</strong>: puerta abierta en la muralla en el "
                    "siglo XVIII para comunicar la ciudad amurallada con el arrabal.</li>"
                    "<li><strong>MNAT</strong>: principal museo de la Tárraco romana, fundado "
                    "en el siglo XIX, junto al Pretorio en la Plaça del Rei.</li>"
                    "</ul>"
                ),
                "materials": "Fichas de las paradas.",
                "heritage_item_title": "Pretorio Romano (Torre del Pretorio)",
            },
            {
                "title": "Trabajo de campo: capas de la Part Alta",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 125,
                "instructions": (
                    "<p>Recorre a pie la <strong>«Ruta del Foro Provincial y la Part "
                    "Alta»</strong> (unos 1,6 km) por sus seis paradas. En cada una:</p>"
                    "<ol>"
                    "<li><strong>Identifica la capa</strong> (romana, medieval, moderna o "
                    "contemporánea) que muestra su ficha y busca una evidencia visible; "
                    "fotografíala.</li>"
                    "<li>En el <strong>Pretorio</strong>, sube a la terraza y dibuja un croquis "
                    "de la vista de la ciudad.</li>"
                    "<li>En el <strong>MNAT</strong>, localiza el mosaico de la Medusa y una "
                    "pieza de epigrafía u objeto cotidiano, y anota qué cuenta de la vida en "
                    "Tárraco.</li>"
                    "<li>En el <strong>Portal del Roser</strong>, busca el escudo de la ciudad.</li>"
                    "</ol>"
                    "<p><strong>Seguridad:</strong> la Part Alta tiene calles empedradas y "
                    "pendientes suaves, y algunos yacimientos tienen accesos con escalones; el "
                    "recorrido no está adaptado para silla de ruedas. Consulta antes horarios "
                    "y condiciones de acceso de los museos y respeta sus normas sobre "
                    "fotografía.</p>"
                ),
                "materials": (
                    "Calzado cómodo, agua, plantilla de línea del tiempo, cuaderno, móvil o "
                    "cámara."
                ),
                "bind_route": True,
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas de la ruta.</p>",
                "materials": "",
                "questions": [
                    # Foro Provincial de Tárraco
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué provincia se administraba desde el Foro Provincial de Tárraco?",
                        "choices": [
                            {"id": "a", "text": "Hispania Citerior Tarraconensis.", "correct": True},
                            {"id": "b", "text": "Bética.", "correct": False},
                            {"id": "c", "text": "Lusitania.", "correct": False},
                            {"id": "d", "text": "Ninguna: era un mercado local.", "correct": False},
                        ],
                        "feedback": "La ficha del Foro Provincial indica que desde él se administraba la provincia Hispania Citerior Tarraconensis, la mayor del Imperio Romano.",
                        "points": 1,
                    },
                    # Foro Provincial de Tárraco
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué espacios integraba el Foro Provincial? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "El recinto de culto imperial.", "correct": True},
                            {"id": "b", "text": "La plaza de representación.", "correct": True},
                            {"id": "c", "text": "El circo.", "correct": True},
                            {"id": "d", "text": "El anfiteatro junto al mar.", "correct": False},
                        ],
                        "feedback": "Según la ficha del Foro Provincial, integraba el recinto de culto imperial, la plaza de representación y el circo.",
                        "points": 1,
                    },
                    # Pretorio Romano (Torre del Pretorio)
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Qué nombre recibe también el Pretorio por haber sido residencia real medieval? Responde con tres palabras.",
                        "correct_response": "Castell del Rei",
                        "feedback": "La ficha del Pretorio explica que su reconversión en residencia real medieval le dio el nombre de «Castell del Rei».",
                        "points": 1,
                    },
                    # Portal del Roser
                    # REVISAR: el feedback repite la datación «siglo XVIII» de la ficha
                    # (pendiente de verificar en data/cities/tarragona.py).
                    {
                        "question_type": "true_false",
                        "prompt": "El Portal del Roser es una puerta romana del siglo I d.C.",
                        "correct_response": "false",
                        "feedback": "Según su ficha, el Portal del Roser se abrió en la muralla en el siglo XVIII.",
                        "points": 1,
                    },
                    # Museo Nacional Arqueológico de Tarragona (MNAT)
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué pieza célebre custodia el MNAT según su ficha?",
                        "choices": [
                            {"id": "a", "text": "El mosaico de la Medusa.", "correct": True},
                            {"id": "b", "text": "La Custodia de Riobamba.", "correct": False},
                            {"id": "c", "text": "La torre de Minerva.", "correct": False},
                            {"id": "d", "text": "El claustro de capiteles esculpidos.", "correct": False},
                        ],
                        "feedback": "La ficha del MNAT destaca entre sus fondos el célebre mosaico de la Medusa.",
                        "points": 1,
                    },
                    # Casa Castellarnau
                    {
                        "question_type": "true_false",
                        "prompt": "La Casa Castellarnau es hoy una sala del Museo de Historia de Tarragona.",
                        "correct_response": "true",
                        "feedback": "La ficha de la Casa Castellarnau indica que hoy es sala del Museo de Historia de Tarragona.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Línea del tiempo y debate: ¿qué capa conservar?",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Ordena en una línea del tiempo común las fotos de las seis paradas. "
                    "Debate: cuando una capa medieval se apoya sobre una romana, ¿qué "
                    "conservar y qué mostrar? ¿Qué aporta que el Pretorio y la Casa "
                    "Castellarnau sean hoy espacios de museo?</p>"
                ),
                "materials": "Fotos y notas del trabajo de campo.",
            },
        ],
    },
    # ── 4 · El territorio de Tárraco ────────────────────────────────────────
    {
        "title": "Más allá de las murallas: la Vía Augusta y el territorio de Tárraco",
        "key": "tarragona:via-augusta",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Docentes en formación recorren en vehículo la Ruta de la Tárraco Monumental "
            "por las afueras —cantera, torre funeraria, arco, villa y mausoleo— para "
            "entender que el patrimonio de Tárraco es un territorio, no solo una ciudad."
        ),
        "objectives": [
            "Explicar de dónde procedían la piedra y el agua de Tárraco a partir del Mèdol y el acueducto.",
            "Clasificar los monumentos de las afueras por tipo y por su relación con la Vía Augusta.",
            "Distinguir entre la identificación popular de un monumento y su fundamento histórico.",
            "Diseñar un itinerario territorial seguro para un grupo adulto.",
        ],
        "subject": "Arqueología / Geografía e Historia",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "project_based",
        "estimated_total_minutes": 360,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Geografía e Historia (LOMLOE) — el paisaje romano del Camp de Tarragona y "
            "la puesta en valor del patrimonio del territorio (competencia específica "
            "7); competencia en conciencia y expresión culturales (CCEC)."
        ),
        "standard_codes": ["GH.CE.7", "CCEC"],
        "route_title": "Ruta de la Tárraco Monumental (afueras)",
        "activities": [
            {
                "title": "¿De dónde salían la piedra y el agua?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Pregunta al grupo: para levantar murallas, templos y circos, ¿de dónde "
                    "sacaba una ciudad romana la piedra? ¿Cómo le llegaba el agua? Recoge "
                    "hipótesis y anuncia que la respuesta está fuera de las murallas.</p>"
                ),
                "materials": "Pizarra.",
            },
            {
                "title": "Piedra y agua para Tárraco",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee las fichas de la <strong>Cantera Romana del Mèdol</strong> y del "
                    "<strong>Acueducto de les Ferreres</strong>:</p>"
                    "<ul>"
                    "<li>Del Mèdol, una gran cantera a cielo abierto junto a la Vía Augusta, "
                    "los romanos extrajeron la piedra para buena parte de Tárraco. La «agulla "
                    "del Mèdol», un pináculo de roca de unos 16 metros, quedó en pie como "
                    "testigo del nivel original del terreno.</li>"
                    "<li>El acueducto, del siglo I d.C., abastecía de agua a Tárraco desde el "
                    "río Francolí; conserva dos pisos de arcos con 217 metros de longitud y 27 "
                    "de altura máxima, y se le conoce como el «Pont del Diable».</li>"
                    "</ul>"
                ),
                "materials": "Fichas de la cantera y del acueducto.",
                "heritage_item_title": "Cantera Romana del Mèdol",
            },
            {
                "title": "Monumentos junto al camino",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Completa una tabla tipo–ubicación–época con las paradas de la ruta:</p>"
                    "<ul>"
                    "<li><strong>Torre de los Escipiones</strong>: torre funeraria del siglo I "
                    "d.C. junto a la antigua Vía Augusta; sus dos figuras esculpidas se "
                    "identifican popularmente —sin fundamento histórico— con los Escipiones.</li>"
                    "<li><strong>Arco de Bará</strong>: arco de triunfo del siglo I d.C. sobre la "
                    "Vía Augusta, levantado por disposición testamentaria de Lucius Licinius "
                    "Sura; de un solo vano y orden corintio, en Roda de Berà.</li>"
                    "<li><strong>Villa Romana de los Munts</strong>: villa costera de Altafulla "
                    "(siglos I-III d.C.) con termas, mosaicos, pinturas murales y un sistema "
                    "hidráulico.</li>"
                    "<li><strong>Mausoleo de Centcelles</strong>: conjunto de Constantí con un "
                    "mosaico paleocristiano del siglo IV d.C. en su cúpula, interpretado como "
                    "mausoleo imperial.</li>"
                    "</ul>"
                    "<p>Discute: ¿qué diferencia hay entre una tradición popular y una "
                    "identificación con fundamento histórico?</p>"
                ),
                "materials": "Fichas de las paradas; tabla tipo–ubicación–época.",
                "heritage_item_title": "Torre de los Escipiones",
            },
            {
                "title": "Trabajo de campo: itinerario por la Vía Augusta",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 240,
                "instructions": (
                    "<p>Realiza en vehículo la <strong>«Ruta de la Tárraco Monumental "
                    "(afueras)»</strong> (unos 55 km de itinerario): Cantera del Mèdol, Torre "
                    "de los Escipiones, Arco de Bará, Villa Romana de los Munts y Mausoleo de "
                    "Centcelles. En cada parada:</p>"
                    "<ol>"
                    "<li><strong>Registra</strong> la ubicación (punto en el mapa del móvil) y "
                    "una foto general.</li>"
                    "<li><strong>Clasifica</strong> el monumento (cantera, funerario, triunfal, "
                    "residencial, mausoleo) y anota su relación con la Vía Augusta según su "
                    "ficha.</li>"
                    "<li><strong>Observa un detalle</strong>: la altura de la agulla del Mèdol "
                    "comparada con una persona; las dos figuras de la Torre de los Escipiones; "
                    "el vano único del Arco de Bará; las termas o mosaicos de los Munts; la "
                    "cúpula de Centcelles.</li>"
                    "</ol>"
                    "<p><strong>Seguridad:</strong> el itinerario es disperso y requiere "
                    "vehículo; quien conduce no toma notas ni fotos. Aparca solo en zonas "
                    "permitidas y mantente lejos de la calzada al fotografiar monumentos "
                    "próximos a la carretera. Los yacimientos al aire libre tienen "
                    "superficies irregulares: lleva calzado de suela firme. Consulta antes "
                    "horarios y condiciones de acceso de cada yacimiento.</p>"
                ),
                "materials": (
                    "Vehículo, mapa o móvil con GPS y batería, calzado de suela firme, agua, "
                    "gorra y protección solar, cuaderno, tabla de clasificación."
                ),
                "bind_route": True,
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 20,
                "instructions": "<p>Responde a partir de las fichas de la ruta y del acueducto.</p>",
                "materials": "",
                "questions": [
                    # Cantera Romana del Mèdol
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué es la «agulla del Mèdol»?",
                        "choices": [
                            {"id": "a", "text": "Un pináculo de roca dejado en pie como testigo del nivel original del terreno.", "correct": True},
                            {"id": "b", "text": "Un pilar del acueducto de les Ferreres.", "correct": False},
                            {"id": "c", "text": "La torre funeraria de los Escipiones.", "correct": False},
                            {"id": "d", "text": "Un obelisco levantado en la plaza del foro.", "correct": False},
                        ],
                        "feedback": "La ficha de la Cantera Romana del Mèdol describe la agulla como un pináculo de roca de unos 16 metros dejado como testigo del nivel original del terreno.",
                        "points": 1,
                    },
                    # Acueducto de les Ferreres (Pont del Diable)
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Con qué nombre popular se conoce el Acueducto de les Ferreres? Responde con tres palabras.",
                        "correct_response": "Pont del Diable",
                        "feedback": "La ficha del Acueducto de les Ferreres indica que se le conoce popularmente como el «Pont del Diable».",
                        "points": 1,
                    },
                    # Torre de los Escipiones
                    {
                        "question_type": "true_false",
                        "prompt": "Está demostrado históricamente que las dos figuras esculpidas de la Torre de los Escipiones representan a los Escipiones.",
                        "correct_response": "false",
                        "feedback": "La ficha de la Torre de los Escipiones aclara que esa identificación es popular y no tiene fundamento histórico.",
                        "points": 1,
                    },
                    # Arco de Bará
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Por disposición de quién se levantó el Arco de Bará?",
                        "choices": [
                            {"id": "a", "text": "Por disposición testamentaria de Lucius Licinius Sura.", "correct": True},
                            {"id": "b", "text": "Por encargo de los Escipiones.", "correct": False},
                            {"id": "c", "text": "Por el obispo Fructuoso.", "correct": False},
                            {"id": "d", "text": "Por la familia Castellarnau.", "correct": False},
                        ],
                        "feedback": "La ficha del Arco de Bará indica que se levantó por disposición testamentaria de Lucius Licinius Sura.",
                        "points": 1,
                    },
                    # Villa Romana de los Munts
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué conserva la Villa Romana de los Munts? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Termas.", "correct": True},
                            {"id": "b", "text": "Mosaicos.", "correct": True},
                            {"id": "c", "text": "Pinturas murales.", "correct": True},
                            {"id": "d", "text": "Una cúpula con un mosaico paleocristiano del siglo IV.", "correct": False},
                        ],
                        "feedback": "La ficha de la Villa de los Munts recoge termas, mosaicos, pinturas murales y un sistema hidráulico; la cúpula con mosaico del siglo IV es la de Centcelles.",
                        "points": 1,
                    },
                    # Mausoleo de Centcelles
                    {
                        "question_type": "true_false",
                        "prompt": "El mosaico de la cúpula de Centcelles incluye escenas de caza y pasajes bíblicos.",
                        "correct_response": "true",
                        "feedback": "La ficha del Mausoleo de Centcelles describe un mosaico con escenas de caza y pasajes bíblicos.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Un territorio, no solo una ciudad",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 35,
                "instructions": (
                    "<p>Con las ubicaciones registradas, dibuja en equipo un mapa del "
                    "territorio de Tárraco que una las paradas por la Vía Augusta. Debate: "
                    "¿por qué tiene sentido que el conjunto Patrimonio de la Humanidad incluya "
                    "lugares lejos de la ciudad? ¿Qué retos plantea visitar y proteger un "
                    "patrimonio tan disperso?</p>"
                ),
                "materials": "Ubicaciones y fotos del trabajo de campo; papel o mapa digital.",
            },
        ],
    },
    # ── 5 · Santa Tecla: fuego, gigantes y bestiario ────────────────────────
    {
        "title": "Fuego, gigantes y dragones: el seguici popular de Santa Tecla",
        "key": "tarragona:seguici-santa-tecla",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Un grupo de personas adultas estudia la fiesta mayor de Tarragona —su "
            "seguici con gigantes, bestiario, Ball de Diables y correfoc— y la leyenda de "
            "Santa Tecla, observa el seguici en la Part Alta con medidas de seguridad y "
            "reflexiona sobre los símbolos que unen a una ciudad."
        ),
        "objectives": [
            "Describir las Fiestas de Santa Tecla y los elementos de su seguici popular.",
            "Identificar las figuras del bestiario y su raíz medieval.",
            "Explicar qué representan el Ball de Diables y el correfoc.",
            "Relacionar la leyenda de Santa Tecla con el imaginario festivo de la ciudad.",
            "Observar una manifestación festiva con criterios de seguridad y respeto.",
        ],
        "subject": "Cultura popular / Patrimonio inmaterial",
        "grade_level": "Personas adultas (grupo de visitantes)",
        "audience": "teacher",
        "pedagogical_approach": "collaborative",
        "estimated_total_minutes": 215,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "LOMLOE — competencia en conciencia y expresión culturales (CCEC: fiestas y "
            "cultura popular catalana) y competencia ciudadana (CC: participación y "
            "cohesión comunitaria)."
        ),
        "standard_codes": ["CCEC", "CC"],
        "activities": [
            {
                "title": "¿Por qué una ciudad saca a la calle dragones y diablos?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Muestra imágenes de gigantes, del dragón y de un grupo de diablos con "
                    "fuego. Pregunta: ¿qué sensación transmiten? ¿Por qué crees que una ciudad "
                    "mantiene figuras como estas en su fiesta mayor?</p>"
                ),
                "materials": "Imágenes del seguici.",
                "heritage_item_title": "Gigantes y Bestiario de Tarragona",
            },
            {
                "title": "La fiesta mayor y su seguici",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee las fichas de las <strong>Fiestas de Santa Tecla</strong> y de "
                    "<strong>Gigantes y Bestiario de Tarragona</strong>:</p>"
                    "<ul>"
                    "<li>Santa Tecla es la fiesta mayor de Tarragona, en torno al 23 de "
                    "septiembre, en honor a la patrona; está declarada Fiesta de Interés "
                    "Turístico Nacional y reúne el seguici popular con gigantes, bestiario de "
                    "fuego, el Ball de Diables y actuaciones castelleras en la Plaça de la "
                    "Font.</li>"
                    "<li>El conjunto de figuras —gigantes, la Cucafera, el dragón, la Víbria, "
                    "el Lleó y los cabezudos— tiene cada una su propio baile y música; el "
                    "bestiario, de raíz medieval, desfila por la Part Alta.</li>"
                    "</ul>"
                    "<p>Prepara una lista de comprobación de figuras para el trabajo de campo.</p>"
                ),
                "materials": "Fichas de la fiesta y del bestiario.",
                "heritage_item_title": "Fiestas de Santa Tecla",
            },
            {
                "title": "Diablos, fuego y leyenda",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Explica tres elementos del imaginario festivo:</p>"
                    "<ul>"
                    "<li><strong>Ball de Diables</strong>: de origen medieval, los «diablos» "
                    "danzan con carretillas de fuego y pirotecnia al ritmo de tambores, "
                    "representando la lucha entre el bien y el mal.</li>"
                    "<li><strong>Correfoc</strong>: celebración nocturna en la que diablos y "
                    "bestias de fuego recorren las calles lanzando chispas, mientras el "
                    "público baila bajo la lluvia de fuego.</li>"
                    "<li><strong>Leyenda de Santa Tecla y el dragón</strong>: tradición oral "
                    "que narra cómo Santa Tecla, discípula del apóstol Pablo, protege a la "
                    "ciudad, y que se entrelaza con el dragón y la Cucafera del seguici.</li>"
                    "</ul>"
                ),
                "materials": "Fichas del Ball de Diables, el correfoc y la leyenda.",
                "heritage_item_title": "Leyenda de Santa Tecla y el dragón",
            },
            {
                "title": "Trabajo de campo: el seguici en la Part Alta",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 105,
                "instructions": (
                    "<p><strong>Durante las Fiestas de Santa Tecla</strong> (en torno al 23 de "
                    "septiembre), observa el paso del seguici popular por la Part Alta:</p>"
                    "<ol>"
                    "<li><strong>Marca</strong> en tu lista las figuras que reconoces "
                    "(gigantes, Cucafera, dragón, Víbria, Lleó, cabezudos).</li>"
                    "<li><strong>Anota</strong> qué música acompaña a cada figura y cómo "
                    "reacciona el público.</li>"
                    "<li><strong>Graba</strong> un audio o video breve desde un lugar seguro.</li>"
                    "</ol>"
                    "<p><strong>En otra época del año</strong>, recorre la Part Alta y "
                    "entrevista (con consentimiento) a un vecino o comerciante sobre su "
                    "figura favorita del seguici y un recuerdo de la fiesta.</p>"
                    "<p><strong>Seguridad ante el fuego:</strong> si asistes al Ball de Diables "
                    "o al correfoc, viste ropa de algodón de manga larga, cúbrete la cabeza "
                    "con gorra o pañuelo, protege ojos y oídos y evita los tejidos sintéticos. "
                    "No te acerques a las carretillas, respeta las indicaciones de la "
                    "organización y acuerda un punto de reencuentro. Pide permiso antes de "
                    "fotografiar de cerca a participantes.</p>"
                ),
                "materials": (
                    "Ropa de algodón de manga larga, gorra o pañuelo, gafas y tapones para los "
                    "oídos, lista de figuras, cuaderno, móvil."
                ),
                "heritage_item_title": "Gigantes y Bestiario de Tarragona",
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas de la fiesta, el seguici y la leyenda.</p>",
                "materials": "",
                "questions": [
                    # Fiestas de Santa Tecla
                    {
                        "question_type": "single_choice",
                        "prompt": "¿En torno a qué fecha se celebran las Fiestas de Santa Tecla?",
                        "choices": [
                            {"id": "a", "text": "El 23 de septiembre.", "correct": True},
                            {"id": "b", "text": "El 15 de agosto.", "correct": False},
                            {"id": "c", "text": "El 1 de enero.", "correct": False},
                            {"id": "d", "text": "Entre diciembre y febrero.", "correct": False},
                        ],
                        "feedback": "La ficha de las Fiestas de Santa Tecla indica que se celebran en torno al 23 de septiembre en honor a la patrona.",
                        "points": 1,
                    },
                    # Gigantes y Bestiario de Tarragona
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué figuras forman parte de Gigantes y Bestiario de Tarragona? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "La Cucafera.", "correct": True},
                            {"id": "b", "text": "La Víbria.", "correct": True},
                            {"id": "c", "text": "El Lleó.", "correct": True},
                            {"id": "d", "text": "El Curiquingue.", "correct": False},
                        ],
                        "feedback": "La ficha de Gigantes y Bestiario nombra a los gigantes, la Cucafera, el dragón, la Víbria, el Lleó y los cabezudos; el Curiquingue pertenece a las fiestas de Riobamba.",
                        "points": 1,
                    },
                    # Gigantes y Bestiario de Tarragona
                    {
                        "question_type": "true_false",
                        "prompt": "El bestiario de Tarragona es una creación reciente, sin raíz medieval.",
                        "correct_response": "false",
                        "feedback": "La ficha de Gigantes y Bestiario indica que el bestiario es de raíz medieval.",
                        "points": 1,
                    },
                    # Ball de Diables de Tarragona
                    {
                        "question_type": "true_false",
                        "prompt": "El Ball de Diables representa la lucha entre el bien y el mal.",
                        "correct_response": "true",
                        "feedback": "La ficha del Ball de Diables de Tarragona explica que representa la lucha entre el bien y el mal.",
                        "points": 1,
                    },
                    # Correfoc
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué caracteriza al correfoc según su ficha?",
                        "choices": [
                            {"id": "a", "text": "Es una celebración nocturna en la que diablos y bestias de fuego recorren las calles lanzando chispas mientras el público baila.", "correct": True},
                            {"id": "b", "text": "Es una torre humana que se levanta en la Plaça de la Font.", "correct": False},
                            {"id": "c", "text": "Es una danza en corro al son de la cobla.", "correct": False},
                            {"id": "d", "text": "Es una procesión de Semana Santa con «armats».", "correct": False},
                        ],
                        "feedback": "La ficha del Correfoc lo describe como una celebración nocturna con diablos y bestias de fuego y el público bailando bajo la lluvia de fuego.",
                        "points": 1,
                    },
                    # Leyenda de Santa Tecla y el dragón
                    {
                        "question_type": "short_answer",
                        "prompt": "¿De qué apóstol fue discípula Santa Tecla según la tradición oral? Responde con una palabra.",
                        "correct_response": "Pablo",
                        "feedback": "La ficha de la Leyenda de Santa Tecla y el dragón la presenta como discípula del apóstol Pablo.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Símbolos que unen",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Comparte en equipos lo observado o las entrevistas. Discute: ¿qué "
                    "dice el bestiario del imaginario de la ciudad? ¿Cómo conviven en una "
                    "misma fiesta la devoción a la patrona, el fuego y la diversión? ¿Qué "
                    "papel tiene el público en que la tradición siga viva?</p>"
                ),
                "materials": "Notas, audios o videos del trabajo de campo.",
            },
        ],
    },
]
