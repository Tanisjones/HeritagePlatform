"""Shared educational content for Riobamba (EducationalResource + LessonPlan).

Consumed by ``manage.py seed_education riobamba``. Content reuses the seeded
Riobamba heritage items (see data/cities/riobamba.py) and aligns lesson plans to
real Ecuadorian MinEduc curriculum standards (see data/curriculum/ec_mineduc.py,
loaded via ``seed_curriculum``). Rich text uses only the tags allowed by
apps/education/sanitize.py (headings, p, ul/ol, strong/em, blockquote, table…).

Keys:
  RESOURCES     — standalone articles/guides tied to heritage items.
  LESSON_PLANS  — the city's published learning units (V3 Fase 4 · B8): five
                  complete plans for adult groups (university students,
                  teacher training, adult visitor groups), each with a
                  hook → explore → explain → field task → quiz → reflect arc.

Accuracy rule: every factual statement in instructions, quiz prompts, answers
and feedback is taken from the description of the bound heritage items/routes
in data/cities/riobamba.py (or from RESOURCES above). Each quiz question carries
a comment naming the item it is checked against. Don't add outside facts.
"""

CITY_SLUG = "riobamba"

RESOURCES = [
    {
        "title": "Riobamba colonial: la ciudad que renació tras el terremoto de 1797",
        "type": "articulo",
        "category": "historia",
        "description": (
            "Un recorrido por la reconstrucción de Riobamba tras el gran terremoto "
            "de 1797 y por los monumentos que conservan la memoria de la antigua ciudad."
        ),
        "content": (
            "<h2>Una ciudad trasladada</h2>"
            "<p>El 4 de febrero de 1797 un violento terremoto destruyó la antigua "
            "Riobamba. La ciudad fue <strong>refundada en la llanura de Tapi</strong>, "
            "su emplazamiento actual, y con ella se levantó un nuevo trazado urbano en "
            "damero alrededor del <em>Parque Maldonado</em>.</p>"
            "<h2>Piedras con memoria</h2>"
            "<p>La <strong>Catedral de Riobamba</strong> es el testimonio más elocuente "
            "de aquella catástrofe: su portada barroca fue rescatada piedra a piedra de "
            "las ruinas de la ciudad antigua y reconstruida entre 1810 y 1835. En su "
            "decoración conviven motivos indígenas y españoles, un rasgo del "
            "<em>mestizaje</em> artístico de la Sierra.</p>"
            "<blockquote>La fachada de la Catedral es, literalmente, la vieja Riobamba "
            "reensamblada en la nueva.</blockquote>"
            "<h2>Para seguir explorando</h2>"
            "<ul>"
            "<li>El <strong>Parque Maldonado</strong>, primera plaza planificada de la ciudad.</li>"
            "<li>El <strong>Teatro León</strong>, joya del neoclásico republicano.</li>"
            "<li>El <strong>Museo de las Conceptas</strong> y su Custodia de Riobamba.</li>"
            "</ul>"
        ),
        "related_items": [
            "Catedral de Riobamba",
            "Parque Maldonado",
            "Teatro León",
            "Museo de las Conceptas",
        ],
    },
    {
        "title": "Sabores de Riobamba: el hornado y la mesa festiva",
        "type": "articulo",
        "category": "gastronomia",
        "description": (
            "El hornado como plato-emblema de la identidad riobambeña: de dónde viene, "
            "cómo se sirve y por qué el Mercado La Merced es su templo."
        ),
        "content": (
            "<h2>El rey de la mesa</h2>"
            "<p>El <strong>hornado</strong> —cerdo asado entero— es el plato más "
            "representativo de la cocina riobambeña. Se sirve con "
            "<em>llapingachos</em>, mote, tortillas de papa y un ají de "
            "<em>chiriucho</em> que lo acompaña.</p>"
            "<h2>El Mercado La Merced</h2>"
            "<p>Su epicentro es el <strong>Mercado La Merced</strong>, donde las "
            "<em>hornaderas</em> —cocineras con décadas de oficio— atienden puestos "
            "que se heredan de madres a hijas. Comer hornado allí es también "
            "participar de un ritual social.</p>"
            "<h2>Más allá del hornado</h2>"
            "<p>La tradición festiva de Chimborazo ofrece otras delicias como la "
            "<strong>fritada</strong> y la <strong>chicha huevona</strong>, bebida de "
            "la zona de Riobamba y Guano popular en Carnaval.</p>"
        ),
        "related_items": [
            "Hornado de Riobamba",
            "Mercado San Francisco",
            "Fritada de Cajón",
            "Chicha Huevona",
        ],
    },
    {
        "title": "Leyendas y tradición oral de Chimborazo",
        "type": "articulo",
        "category": "tradiciones",
        "description": (
            "Cómo la tradición oral —leyendas, coplas y danzas— guarda la memoria y "
            "los valores de la comunidad riobambeña."
        ),
        "content": (
            "<h2>La memoria que se cuenta</h2>"
            "<p>Antes que los libros, fue la voz. En Chimborazo, las "
            "<strong>leyendas</strong> explican el mundo y transmiten valores. La "
            "<em>Leyenda del Luterano</em>, por ejemplo, explica la cabeza cortada del "
            "escudo de Riobamba a partir de un suceso ocurrido hacia 1575.</p>"
            "<h2>Coplas y danzas</h2>"
            "<p>En Carnaval, las <strong>coplas</strong> —versos rimados, a menudo "
            "picarescos— tejen el humor y la crítica social de los pueblos. Y en las "
            "procesiones del <em>Pase del Niño</em> danza el "
            "<strong>Curiquingue</strong>, ave sagrada de los Andes, con sus grandes "
            "alas de colores.</p>"
            "<h2>Un patrimonio vivo</h2>"
            "<p>Estas expresiones no están en vitrinas: se cantan, se bailan y se "
            "cuentan cada año. Documentarlas y practicarlas es mantenerlas vivas.</p>"
        ),
        "related_items": [
            "Leyenda del Luterano",
            "Coplas del Carnaval",
            "Danza de los Curiquingues",
            "Pase del Niño",
        ],
    },
    {
        "title": "Guía de lectura del patrimonio arquitectónico riobambeño",
        "type": "guia-didactica",
        "category": "arte-arquitectura",
        "description": (
            "Una guía breve para que estudiantes aprendan a 'leer' un edificio "
            "histórico: estilo, materiales, función y contexto."
        ),
        "content": (
            "<h2>¿Cómo se lee un edificio?</h2>"
            "<p>Observar patrimonio es más que mirar. Propón a tus estudiantes cuatro "
            "preguntas ante cada monumento:</p>"
            "<ol>"
            "<li><strong>¿Qué estilo tiene?</strong> Barroco, neoclásico, republicano…</li>"
            "<li><strong>¿De qué está hecho?</strong> Piedra, adobe, ladrillo, hierro.</li>"
            "<li><strong>¿Para qué se construyó?</strong> Culto, poder, comercio, transporte.</li>"
            "<li><strong>¿Qué nos dice de su época?</strong></li>"
            "</ol>"
            "<h2>Tres casos para practicar</h2>"
            "<table>"
            "<thead><tr><th>Edificio</th><th>Estilo</th><th>Función original</th></tr></thead>"
            "<tbody>"
            "<tr><td>Catedral de Riobamba</td><td>Barroco</td><td>Culto religioso</td></tr>"
            "<tr><td>Teatro León</td><td>Neoclásico</td><td>Residencia, luego teatro</td></tr>"
            "<tr><td>Estación del Ferrocarril</td><td>Republicano</td><td>Transporte</td></tr>"
            "</tbody>"
            "</table>"
            "<p><em>Sugerencia:</em> combina esta guía con una visita al centro "
            "histórico o con el recorrido «Paseo del Centro Histórico».</p>"
        ),
        "related_items": [
            "Catedral de Riobamba",
            "Teatro León",
            "Estación del Ferrocarril",
        ],
    },
]


_LICENSE = "CC-BY-4.0"
_RES_COLONIAL = "Riobamba colonial: la ciudad que renació tras el terremoto de 1797"
_RES_SABORES = "Sabores de Riobamba: el hornado y la mesa festiva"
_RES_LEYENDAS = "Leyendas y tradición oral de Chimborazo"
_RES_GUIA = "Guía de lectura del patrimonio arquitectónico riobambeño"

LESSON_PLANS = [
    # ── 1 · Centro histórico ────────────────────────────────────────────────
    {
        "title": "Nuestro centro histórico: leer la ciudad de Riobamba",
        "key": "riobamba:centro-historico",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Un grupo de estudiantes universitarios o docentes en formación recorre "
            "el centro histórico de Riobamba, relaciona sus edificios con la "
            "reconstrucción de la ciudad tras el terremoto de 1797 y elabora en el "
            "terreno una ficha patrimonial de un monumento."
        ),
        "objectives": [
            "Identificar los cinco hitos del recorrido «Paseo del Centro Histórico» y su función original y actual.",
            "Relacionar la portada de la Catedral con la reconstrucción de Riobamba tras el terremoto de 1797.",
            "Aplicar las cuatro preguntas de lectura de un edificio (estilo, material, función, época) en una ficha de campo.",
            "Diseñar una adaptación de la actividad para trabajarla con estudiantes de Educación Básica.",
        ],
        "subject": "Estudios Sociales / Didáctica del patrimonio",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "inquiry",
        "estimated_total_minutes": 225,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Formación docente — destrezas MinEduc de patrimonio local: edificios y "
            "su función social (CS.2.1.4), ubicación en planos (CS.2.3.6), historia "
            "local desde el patrimonio (CS.4.1.1) y valor de la arquitectura (ECA.3.3.8)."
        ),
        "standard_codes": ["CS.2.1.4", "CS.2.3.6", "CS.4.1.1", "ECA.3.3.8"],
        "route_title": "Paseo del Centro Histórico",
        "activities": [
            {
                "title": "¿Qué sabemos de nuestra ciudad?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Proyecta una imagen del <strong>Parque Maldonado</strong> y pregunta "
                    "al grupo: ¿reconocen este lugar?, ¿qué edificios lo rodean?, ¿por qué "
                    "creen que una plaza así está en el centro de la ciudad? Anota en la "
                    "pizarra lo que el grupo ya sabe y lo que quiere averiguar.</p>"
                ),
                "materials": "Proyector o impresión de la imagen del parque; pizarra.",
                "heritage_item_title": "Parque Maldonado",
            },
            {
                "title": "La ciudad que renació",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee con el grupo el recurso <em>«Riobamba colonial»</em> y la ficha de "
                    "la <strong>Catedral de Riobamba</strong>. Subraya tres ideas:</p>"
                    "<ul>"
                    "<li>El terremoto de 1797 destruyó la antigua Riobamba.</li>"
                    "<li>La fachada barroca de la Catedral fue rescatada piedra a piedra de "
                    "las ruinas y reconstruida en su emplazamiento actual entre 1810 y 1835.</li>"
                    "<li>Su portada combina elementos decorativos indígenas y españoles.</li>"
                    "</ul>"
                    "<p>Presenta las cuatro preguntas de la <em>«Guía de lectura del "
                    "patrimonio arquitectónico»</em> (estilo, material, función, época) que "
                    "se usarán en el recorrido.</p>"
                ),
                "materials": "Recursos 'Riobamba colonial' y 'Guía de lectura del patrimonio arquitectónico' (biblioteca de la plataforma).",
                "heritage_item_title": "Catedral de Riobamba",
                "resource_title": _RES_COLONIAL,
            },
            {
                "title": "Planificamos el recorrido",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Abre el recorrido <strong>«Paseo del Centro Histórico»</strong> en el "
                    "mapa de la plataforma. Localiza sus cinco paradas: Parque Maldonado, "
                    "Catedral de Riobamba, Teatro León, Museo de las Conceptas y Estación "
                    "del Ferrocarril. Reparte una parada «experta» a cada equipo, que leerá "
                    "su ficha antes de salir.</p>"
                ),
                "materials": "Acceso a la plataforma (móvil o computador).",
                "bind_route": True,
                "resource_title": _RES_GUIA,
            },
            {
                "title": "Trabajo de campo: ficha patrimonial en el centro histórico",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 120,
                "instructions": (
                    "<p>Recorre a pie el <strong>«Paseo del Centro Histórico»</strong> "
                    "(unos 1,5 km; duración estimada de dos horas). En cada parada:</p>"
                    "<ol>"
                    "<li><strong>Observa</strong> la fachada y anota un material visible y un "
                    "elemento decorativo.</li>"
                    "<li><strong>Fotografía</strong> una vista general y un detalle. No "
                    "fotografíes de cerca a personas sin su permiso.</li>"
                    "<li><strong>Registra</strong> en la ficha: nombre, para qué se construyó, "
                    "uso actual y qué dice de su época (según su ficha en la plataforma).</li>"
                    "<li>Dibuja un <strong>croquis</strong> que sitúe el edificio respecto al "
                    "Parque Maldonado.</li>"
                    "</ol>"
                    "<p>En la Catedral, busca en la portada motivos que puedan ser de "
                    "tradición indígena o española y anota tu hipótesis.</p>"
                    "<p><strong>Seguridad:</strong> la mayoría de las calles están pavimentadas "
                    "pero algunas aceras son estrechas: camina en fila, cruza por los pasos "
                    "peatonales y acuerda un punto de reencuentro en el Parque Maldonado.</p>"
                ),
                "materials": (
                    "Calzado cómodo, agua, cuaderno de campo o ficha impresa, lápiz, móvil o "
                    "cámara con batería cargada."
                ),
                "bind_route": True,
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 20,
                "instructions": (
                    "<p>Responde individualmente. Todas las respuestas se pueden comprobar "
                    "en las fichas de los lugares visitados.</p>"
                ),
                "materials": "",
                "questions": [
                    # Catedral de Riobamba
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué ocurrió con la fachada barroca de la Catedral de Riobamba tras el terremoto de 1797?",
                        "choices": [
                            {"id": "a", "text": "Se rescató piedra a piedra de las ruinas de la antigua Riobamba y se reconstruyó en su emplazamiento actual.", "correct": True},
                            {"id": "b", "text": "Resistió el terremoto y quedó en pie en su lugar original.", "correct": False},
                            {"id": "c", "text": "Se trasladó al Museo de las Conceptas.", "correct": False},
                            {"id": "d", "text": "Se sustituyó por una fachada neoclásica nueva.", "correct": False},
                        ],
                        "feedback": "Según la ficha de la Catedral de Riobamba, su fachada fue rescatada piedra a piedra de las ruinas y reconstruida entre 1810 y 1835.",
                        "points": 1,
                    },
                    # Catedral de Riobamba
                    {
                        "question_type": "true_false",
                        "prompt": "La portada de la Catedral de Riobamba combina elementos decorativos indígenas y españoles.",
                        "correct_response": "true",
                        "feedback": "La ficha de la Catedral de Riobamba indica que su portada combina elementos decorativos indígenas y españoles.",
                        "points": 1,
                    },
                    # Parque Maldonado
                    {
                        "question_type": "single_choice",
                        "prompt": "¿En honor a quién lleva su nombre el Parque Maldonado?",
                        "choices": [
                            {"id": "a", "text": "Al sabio riobambeño Pedro Vicente Maldonado.", "correct": True},
                            {"id": "b", "text": "A la familia León Romero.", "correct": False},
                            {"id": "c", "text": "Al primer obispo de la ciudad.", "correct": False},
                            {"id": "d", "text": "A un barrio artesanal de la ciudad.", "correct": False},
                        ],
                        "feedback": "La ficha del Parque Maldonado explica que fue nombrado en honor al sabio riobambeño Pedro Vicente Maldonado.",
                        "points": 1,
                    },
                    # Museo de las Conceptas
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué exhibe el Museo de las Conceptas según su ficha? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Pintura y escultura de la Escuela Quiteña.", "correct": True},
                            {"id": "b", "text": "Ornamentos coloniales.", "correct": True},
                            {"id": "c", "text": "La Custodia de Riobamba.", "correct": True},
                            {"id": "d", "text": "Locomotoras del ferrocarril transandino.", "correct": False},
                        ],
                        "feedback": "La ficha del Museo de las Conceptas menciona pintura y escultura de la Escuela Quiteña, ornamentos coloniales y la Custodia de Riobamba; el museo del tren está en la Estación del Ferrocarril.",
                        "points": 1,
                    },
                    # Teatro León
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué institución tiene hoy su sede en el Teatro León?",
                        "choices": [
                            {"id": "a", "text": "La Orquesta Sinfónica Municipal de Riobamba.", "correct": True},
                            {"id": "b", "text": "El museo del tren.", "correct": False},
                            {"id": "c", "text": "El Museo de Arte Religioso.", "correct": False},
                            {"id": "d", "text": "El mercado municipal.", "correct": False},
                        ],
                        "feedback": "Según la ficha del Teatro León, hoy es sede de la Orquesta Sinfónica Municipal de Riobamba.",
                        "points": 1,
                    },
                    # Estación del Ferrocarril
                    {
                        "question_type": "short_answer",
                        "prompt": "¿En qué año se inauguró la Estación del Ferrocarril de Riobamba? Escribe solo el número.",
                        "correct_response": "1925",
                        "feedback": "La ficha de la Estación del Ferrocarril indica que se inauguró el 1 de enero de 1925.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Ponemos en común y lo llevamos al aula",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Cada equipo presenta la ficha de su parada «experta». Después, "
                    "en grupo:</p>"
                    "<ul>"
                    "<li>¿Qué edificio cambió más de función a lo largo del tiempo?</li>"
                    "<li>¿Por qué es importante cuidar estos edificios?</li>"
                    "<li>¿Cómo adaptarías esta salida para un grupo de Educación Básica?</li>"
                    "</ul>"
                ),
                "materials": "Fichas de campo completadas.",
            },
        ],
    },
    # ── 2 · Gastronomía y tradición oral ────────────────────────────────────
    {
        "title": "Sabores y leyendas: patrimonio inmaterial de Riobamba",
        "key": "riobamba:sabores-y-leyendas",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Un grupo de personas adultas recorre la Ruta Gastronómica de Riobamba, "
            "documenta con una breve entrevista el saber de quienes cocinan y lee la "
            "Leyenda del Luterano para reconocer cómo la comida y la palabra guardan "
            "la memoria colectiva."
        ),
        "objectives": [
            "Reconocer platos y bebidas tradicionales de Riobamba como patrimonio inmaterial.",
            "Documentar en el terreno, con consentimiento, el saber de quienes preparan la comida tradicional.",
            "Analizar la Leyenda del Luterano identificando qué explica sobre el escudo de la ciudad.",
            "Elaborar una ficha de sabor que difunda una tradición local.",
        ],
        "subject": "Educación Cultural y Artística / Lengua y Literatura",
        "grade_level": "Personas adultas (grupo de visitantes)",
        "audience": "teacher",
        "pedagogical_approach": "project_based",
        "estimated_total_minutes": 290,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Patrimonio inmaterial y tradición oral — mercados y oficios tradicionales "
            "(CS.3.2.12), leyendas locales (LL.3.5.5), relatos a partir de entrevistas "
            "(LL.3.1.4) y documentación de expresiones culturales (ECA.3.2.6)."
        ),
        "standard_codes": ["CS.3.2.12", "LL.3.5.5", "LL.3.1.4", "ECA.3.2.6"],
        "route_title": "Ruta Gastronómica de Riobamba",
        "activities": [
            {
                "title": "El mapa de nuestros sabores y relatos",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Pregunta al grupo qué plato típico y qué leyenda de Riobamba o de "
                    "su propia región conocen, y quién se los enseñó. Registra las "
                    "respuestas en dos columnas: <em>sabores</em> y <em>relatos</em>.</p>"
                ),
                "materials": "Pizarra o papelógrafo.",
            },
            {
                "title": "El hornado y la mesa festiva",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee el recurso <em>«Sabores de Riobamba»</em> y las fichas del "
                    "<strong>Hornado de Riobamba</strong>, la <strong>Fritada de Cajón</strong> "
                    "y la <strong>Chicha Huevona</strong>. Completa una tabla con: qué es, "
                    "con qué se sirve o de qué se elabora y en qué ocasión o lugar se toma.</p>"
                    "<p>Comenta el papel de las <em>hornaderas</em> del Mercado La Merced, que "
                    "sirven el hornado en puestos con décadas de tradición.</p>"
                ),
                "materials": "Recurso 'Sabores de Riobamba'; tabla de análisis.",
                "heritage_item_title": "Hornado de Riobamba",
                "resource_title": _RES_SABORES,
            },
            {
                "title": "Leyendas que explican el mundo",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee la ficha de la <strong>Leyenda del Luterano</strong> y el recurso "
                    "<em>«Leyendas y tradición oral de Chimborazo»</em>. Analiza con el grupo:</p>"
                    "<ul>"
                    "<li>¿Qué elemento del escudo de Riobamba explica la leyenda?</li>"
                    "<li>¿Cuándo y en qué fiesta se sitúan los hechos?</li>"
                    "<li>¿Por qué la ficha dice que el médico «habría» agredido a un sacerdote? "
                    "¿Qué diferencia hay entre una leyenda y un hecho documentado?</li>"
                    "</ul>"
                ),
                "materials": "Recurso 'Leyendas y tradición oral de Chimborazo'.",
                "heritage_item_title": "Leyenda del Luterano",
                "resource_title": _RES_LEYENDAS,
            },
            {
                "title": "Trabajo de campo: la Ruta Gastronómica",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 180,
                "instructions": (
                    "<p>Recorre la <strong>«Ruta Gastronómica de Riobamba»</strong> (unos 2 km; "
                    "duración estimada de tres horas) con sus paradas del hornado, la fritada "
                    "de cajón, la chicha huevona y el Mercado San Francisco. En cada parada:</p>"
                    "<ol>"
                    "<li><strong>Observa y anota</strong> el plato o la bebida, sus "
                    "acompañamientos y quién lo prepara o lo sirve.</li>"
                    "<li><strong>Pide permiso</strong> antes de fotografiar un puesto o a una "
                    "persona.</li>"
                    "<li>Si alguien acepta, haz una <strong>entrevista breve</strong> (tres "
                    "preguntas: desde cuándo atiende el puesto, quién le enseñó, qué ocasión "
                    "asocia con el plato). Graba el audio solo con su consentimiento.</li>"
                    "</ol>"
                    "<p><strong>Seguridad y salud:</strong> la chicha huevona lleva huevo crudo, "
                    "cerveza y licor; su degustación es opcional (abstente si conduces, si "
                    "estás embarazada o si tienes alguna alergia o restricción). Respeta el "
                    "ritmo de trabajo de los puestos y no bloquees los pasillos del mercado.</p>"
                ),
                "materials": (
                    "Dinero en efectivo para la degustación (la ruta indica un costo estimado "
                    "por persona), cuaderno, móvil para fotos y audio, guion de entrevista, "
                    "calzado cómodo."
                ),
                "bind_route": True,
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde individualmente a partir de las fichas de la ruta y de la leyenda.</p>",
                "materials": "",
                "questions": [
                    # Hornado de Riobamba
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué es el hornado según su ficha?",
                        "choices": [
                            {"id": "a", "text": "Cerdo asado entero.", "correct": True},
                            {"id": "b", "text": "Cerdo cocido lentamente en su propia grasa.", "correct": False},
                            {"id": "c", "text": "Una bebida de chicha de jora con huevo.", "correct": False},
                            {"id": "d", "text": "Una sopa de papa.", "correct": False},
                        ],
                        "feedback": "La ficha del Hornado de Riobamba lo define como un plato tradicional de cerdo asado entero.",
                        "points": 1,
                    },
                    # Hornado de Riobamba
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Con qué se sirve el hornado? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Llapingachos.", "correct": True},
                            {"id": "b", "text": "Mote.", "correct": True},
                            {"id": "c", "text": "Ají de chiriucho.", "correct": True},
                            {"id": "d", "text": "Salsa romesco.", "correct": False},
                        ],
                        "feedback": "La ficha del Hornado de Riobamba indica que se sirve con llapingachos, mote, tortillas de papa y ají de chiriucho.",
                        "points": 1,
                    },
                    # Fritada de Cajón
                    {
                        "question_type": "true_false",
                        "prompt": "La fritada de cajón es un plato exclusivo de Riobamba que no se prepara en el resto de la sierra.",
                        "correct_response": "false",
                        "feedback": "La ficha de la Fritada de Cajón la presenta como un plato clásico de la sierra ecuatoriana que en Riobamba se sirve en los mercados.",
                        "points": 1,
                    },
                    # Chicha Huevona
                    {
                        "question_type": "single_choice",
                        "prompt": "¿En qué celebración es popular la chicha huevona?",
                        "choices": [
                            {"id": "a", "text": "En Carnaval.", "correct": True},
                            {"id": "b", "text": "En el Pase del Niño.", "correct": False},
                            {"id": "c", "text": "En la fiesta de San Pedro.", "correct": False},
                            {"id": "d", "text": "En Semana Santa.", "correct": False},
                        ],
                        "feedback": "La ficha de la Chicha Huevona dice que se sirve batida y espumosa y es popular en Carnaval.",
                        "points": 1,
                    },
                    # Leyenda del Luterano
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Qué elemento del escudo de Riobamba explica la Leyenda del Luterano? Responde con dos palabras.",
                        "correct_response": "cabeza cortada",
                        "feedback": "La ficha de la Leyenda del Luterano explica que la leyenda da cuenta de la cabeza cortada del escudo de Riobamba.",
                        "points": 1,
                    },
                    # Mercado San Francisco
                    {
                        "question_type": "true_false",
                        "prompt": "El Mercado San Francisco está junto a la iglesia de San Francisco y es conocido por su comida típica, sus flores y sus artesanías.",
                        "correct_response": "true",
                        "feedback": "La ficha del Mercado San Francisco lo sitúa junto a la iglesia de San Francisco y destaca su comida típica, flores y artesanías.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Creamos una ficha de sabor y reflexionamos",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>En equipos, convierte las notas y entrevistas del recorrido en una "
                    "<strong>ficha de sabor</strong> (plato, ingredientes o acompañamientos, "
                    "ocasión, quién lo prepara y cómo aprendió). Cierra con una conversación: "
                    "si estas tradiciones no se practican, ¿qué se pierde?, ¿cómo podemos "
                    "ayudar a mantenerlas vivas sin convertirlas en un simple espectáculo?</p>"
                ),
                "materials": "Notas y grabaciones del trabajo de campo.",
            },
        ],
    },
    # ── 3 · Patrimonio religioso, terremotos y mestizaje ────────────────────
    {
        "title": "Fe, piedra y mestizaje: el patrimonio religioso de Riobamba y Colta",
        "key": "riobamba:patrimonio-religioso",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Estudiantes universitarios comparan la Catedral de Riobamba y la Iglesia "
            "de Balbanera —dos templos marcados por terremotos— y el arte del Museo de "
            "las Conceptas, leen una portada in situ y debaten qué significa la "
            "autenticidad en un edificio reconstruido."
        ),
        "objectives": [
            "Comparar cómo la Catedral de Riobamba y la Iglesia de Balbanera conservan la memoria de su edificio anterior a un terremoto.",
            "Reconocer en la decoración de las portadas la convivencia de tradiciones indígenas y españolas.",
            "Describir la colección del Museo de las Conceptas y su pieza más célebre.",
            "Argumentar una postura sobre autenticidad y reconstrucción del patrimonio.",
        ],
        "subject": "Historia del Arte / Estudios Sociales",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "constructivist",
        "estimated_total_minutes": 200,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Formación docente — valor estético y simbólico de la arquitectura "
            "(ECA.3.3.8), cambios y permanencias del espacio urbano (CS.3.1.11), "
            "historia local desde el patrimonio (CS.4.1.1) y contraste de fuentes (CS.4.1.2)."
        ),
        "standard_codes": ["ECA.3.3.8", "CS.3.1.11", "CS.4.1.1", "CS.4.1.2"],
        "route_title": "Paseo del Centro Histórico",
        "activities": [
            {
                "title": "¿Qué queda después de un terremoto?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Muestra imágenes de la <strong>Catedral de Riobamba</strong> y de la "
                    "<strong>Iglesia de Balbanera</strong> sin decir sus nombres. Pregunta: "
                    "si un terremoto destruye un templo, ¿qué decide una comunidad salvar? "
                    "¿Un edificio reconstruido sigue siendo el mismo edificio? Recoge las "
                    "primeras respuestas para retomarlas al final.</p>"
                ),
                "materials": "Imágenes de ambos templos.",
                "heritage_item_title": "Catedral de Riobamba",
            },
            {
                "title": "Dos templos, un mismo terremoto",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Lee en parejas las fichas de la <strong>Iglesia de Balbanera</strong> "
                    "y de la <strong>Catedral de Riobamba</strong> y completa una tabla "
                    "comparativa:</p>"
                    "<table><thead><tr><th></th><th>Iglesia de Balbanera</th><th>Catedral de Riobamba</th></tr></thead>"
                    "<tbody>"
                    "<tr><td>Ubicación</td><td>Junto a la laguna de Colta</td><td>Preside el Parque Maldonado</td></tr>"
                    "<tr><td>Terremoto</td><td>1797</td><td>1797</td></tr>"
                    "<tr><td>Qué se conserva</td><td>Solo la fachada de piedra conserva elementos originales del siglo XVI</td><td>La fachada barroca, rescatada piedra a piedra y reconstruida entre 1810 y 1835</td></tr>"
                    "<tr><td>Decoración</td><td>Detalles de talla indígena</td><td>Elementos decorativos indígenas y españoles</td></tr>"
                    "</tbody></table>"
                    "<p>Añade una fila propia con una pregunta que te gustaría investigar.</p>"
                ),
                "materials": "Fichas de ambos templos (plataforma).",
                "heritage_item_title": "Iglesia de Balbanera",
            },
            {
                "title": "El arte religioso en el museo",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 20,
                "instructions": (
                    "<p>Presenta el <strong>Museo de las Conceptas</strong>: un Museo de Arte "
                    "Religioso en el Convento de la Inmaculada Concepción (Madres Conceptas), "
                    "inaugurado en 1980, que exhibe pintura y escultura de la Escuela Quiteña, "
                    "ornamentos coloniales y la Custodia de Riobamba, una joya de oro y "
                    "piedras preciosas.</p>"
                    "<p>Relaciona la colección con la idea de <em>mestizaje</em> artístico de la "
                    "Sierra que plantea el recurso <em>«Riobamba colonial»</em>.</p>"
                ),
                "materials": "Ficha del museo; recurso 'Riobamba colonial'.",
                "heritage_item_title": "Museo de las Conceptas",
                "resource_title": _RES_COLONIAL,
            },
            {
                "title": "Trabajo de campo: leer una portada in situ",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 90,
                "instructions": (
                    "<p>Ve a la <strong>Catedral de Riobamba</strong> (calle 5 de Junio, entre "
                    "José Veloz y Espejo; preside el Parque Maldonado). Desde la acera o el "
                    "parque:</p>"
                    "<ol>"
                    "<li><strong>Dibuja</strong> un esquema de la portada y marca sus partes.</li>"
                    "<li><strong>Fotografía</strong> una vista general y tres detalles "
                    "decorativos.</li>"
                    "<li><strong>Clasifica</strong> cada detalle como «posible tradición "
                    "indígena», «posible tradición española» o «no lo sé», y justifica tu "
                    "decisión.</li>"
                    "<li><strong>Busca</strong> indicios que podrían relacionarse con el "
                    "reensamblaje de la fachada (juntas, piezas que no encajan) y anótalos "
                    "como hipótesis, no como conclusiones.</li>"
                    "</ol>"
                    "<p>Si el horario lo permite, continúa al <strong>Museo de las "
                    "Conceptas</strong> (Argentinos y Juan Larrea) y localiza la Custodia de "
                    "Riobamba.</p>"
                    "<p><strong>Respeto y seguridad:</strong> la Catedral es un lugar de culto: "
                    "guarda silencio, no uses flash y no fotografíes durante las celebraciones. "
                    "Al observar la fachada, no te detengas en la calzada; consulta antes los "
                    "horarios de visita del museo.</p>"
                ),
                "materials": "Cuaderno, lápiz, móvil o cámara, ficha de clasificación de detalles.",
                "heritage_item_title": "Catedral de Riobamba",
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas de los dos templos y del museo.</p>",
                "materials": "",
                "questions": [
                    # Iglesia de Balbanera
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Junto a qué lugar se inauguró la Iglesia de Balbanera?",
                        "choices": [
                            {"id": "a", "text": "Junto a la laguna de Colta.", "correct": True},
                            {"id": "b", "text": "Frente al Parque Maldonado.", "correct": False},
                            {"id": "c", "text": "Frente al Parque Sucre.", "correct": False},
                            {"id": "d", "text": "Junto a la Estación del Ferrocarril.", "correct": False},
                        ],
                        "feedback": "La ficha de la Iglesia de Balbanera indica que fue inaugurada el 15 de agosto de 1534 junto a la laguna de Colta.",
                        "points": 1,
                    },
                    # Iglesia de Balbanera
                    {
                        "question_type": "true_false",
                        "prompt": "Tras el terremoto de 1797, la Iglesia de Balbanera conservó intacto todo su templo del siglo XVI.",
                        "correct_response": "false",
                        "feedback": "Según la ficha de la Iglesia de Balbanera, el templo fue reconstruido en gran parte y solo su fachada de piedra conserva elementos originales del siglo XVI.",
                        "points": 1,
                    },
                    # Catedral de Riobamba
                    {
                        "question_type": "short_answer",
                        "prompt": "¿En qué año fue el terremoto tras el cual la fachada de la Catedral de Riobamba se rescató de las ruinas de la antigua ciudad? Escribe solo el número.",
                        "correct_response": "1797",
                        "feedback": "La ficha de la Catedral de Riobamba sitúa el rescate de su fachada tras el terremoto de 1797.",
                        "points": 1,
                    },
                    # Catedral de Riobamba + Iglesia de Balbanera
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué tienen en común, según sus fichas, la Catedral de Riobamba y la Iglesia de Balbanera?",
                        "choices": [
                            {"id": "a", "text": "En ambas, la fachada es la parte que conserva la memoria del edificio anterior al terremoto.", "correct": True},
                            {"id": "b", "text": "Ambas se inauguraron en 1534.", "correct": False},
                            {"id": "c", "text": "Ambas funcionan hoy como museos.", "correct": False},
                            {"id": "d", "text": "Ambas presiden el Parque Maldonado.", "correct": False},
                        ],
                        "feedback": "La fachada de la Catedral se rescató de las ruinas de 1797 y la de Balbanera es la única parte con elementos originales tras ese mismo terremoto, según sus fichas.",
                        "points": 1,
                    },
                    # Museo de las Conceptas
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué datos corresponden al Museo de las Conceptas? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Está en el Convento de la Inmaculada Concepción.", "correct": True},
                            {"id": "b", "text": "Se inauguró en 1980.", "correct": True},
                            {"id": "c", "text": "Exhibe pintura y escultura de la Escuela Quiteña.", "correct": True},
                            {"id": "d", "text": "Es reconocido como la primera iglesia católica de Ecuador.", "correct": False},
                        ],
                        "feedback": "La ficha del Museo de las Conceptas recoge el convento, la fecha de 1980 y la Escuela Quiteña; la primera iglesia católica de Ecuador es la de Balbanera.",
                        "points": 1,
                    },
                    # Museo de las Conceptas
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Cuál es la pieza más célebre del Museo de las Conceptas?",
                        "choices": [
                            {"id": "a", "text": "La Custodia de Riobamba.", "correct": True},
                            {"id": "b", "text": "La portada barroca de la Catedral.", "correct": False},
                            {"id": "c", "text": "El escudo de la ciudad.", "correct": False},
                            {"id": "d", "text": "Una locomotora del ferrocarril transandino.", "correct": False},
                        ],
                        "feedback": "La ficha del Museo de las Conceptas señala la Custodia de Riobamba, joya de oro y piedras preciosas, como su pieza más célebre.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Debate: autenticidad y reconstrucción",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Retoma las respuestas del inicio. Organiza un debate breve con dos "
                    "posturas: «un edificio reconstruido conserva su autenticidad si conserva "
                    "su memoria» frente a «solo es auténtico el material original». Cada "
                    "equipo debe apoyarse en lo observado en la portada y en las fichas de "
                    "los dos templos. Cierra con una frase de síntesis por equipo.</p>"
                ),
                "materials": "Notas y fotos del trabajo de campo.",
            },
        ],
    },
    # ── 4 · Fiesta, danza y oralidad ────────────────────────────────────────
    {
        "title": "Fiesta, danza y copla: el Pase del Niño y el Carnaval en Riobamba",
        "key": "riobamba:pase-del-nino-y-carnaval",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Docentes en formación analizan el Pase del Niño, la Danza de los "
            "Curiquingues y las coplas del Carnaval como patrimonio vivo, hacen un "
            "registro etnográfico respetuoso en el centro histórico y reflexionan "
            "sobre documentar sin apropiarse de una fiesta."
        ),
        "objectives": [
            "Describir el Pase del Niño, sus personajes y su reconocimiento patrimonial.",
            "Explicar el significado del curiquingue y cómo lo representa su danza.",
            "Reconocer las coplas del Carnaval como tradición oral viva.",
            "Realizar un registro etnográfico con criterios éticos de consentimiento.",
        ],
        "subject": "Educación Cultural y Artística",
        "grade_level": "Universidad / formación del profesorado",
        "audience": "teacher",
        "pedagogical_approach": "collaborative",
        "estimated_total_minutes": 210,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Formación docente — fiestas y tradiciones de la comunidad (CS.2.2.5), "
            "celebraciones y rituales (ECA.2.3.5), danzas y sus significados "
            "(EF.3.3.2), coplas (LL.2.5.3) y registro audiovisual del patrimonio "
            "inmaterial (ECA.4.2.10)."
        ),
        "standard_codes": ["CS.2.2.5", "ECA.2.3.5", "EF.3.3.2", "LL.2.5.3", "ECA.4.2.10"],
        "activities": [
            {
                "title": "¿Qué convierte una fiesta en patrimonio?",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Pide a cada persona que recuerde una fiesta de su infancia: qué se "
                    "oía, quién participaba, qué personajes aparecían. Pregunta después: "
                    "¿qué tendría que ocurrir para que esa fiesta se declarara patrimonio? "
                    "¿Quién debería decidirlo?</p>"
                ),
                "materials": "Pizarra.",
            },
            {
                "title": "El Pase del Niño y sus personajes",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Lee la ficha del <strong>Pase del Niño</strong>: una festividad "
                    "religiosa celebrada entre diciembre y febrero, con procesiones que "
                    "recorren el centro histórico acompañadas de personajes como el "
                    "Curiquingue, el Diablo Huma y bandas de pueblo. Está declarada "
                    "Patrimonio Cultural Inmaterial del cantón Riobamba y se celebra desde "
                    "inicios del siglo XX.</p>"
                    "<p>Elabora con el grupo una lista de personajes y elementos que se "
                    "buscarán en el trabajo de campo.</p>"
                ),
                "materials": "Ficha del Pase del Niño; recurso 'Leyendas y tradición oral de Chimborazo'.",
                "heritage_item_title": "Pase del Niño",
                "resource_title": _RES_LEYENDAS,
            },
            {
                "title": "El curiquingue y la copla",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Explica la <strong>Danza de los Curiquingues</strong>: una danza "
                    "ancestral andina en honor al curiquingue, ave considerada sagrada por los "
                    "incas y augurio de buenas cosechas. Los danzantes visten grandes alas de "
                    "colores y un tocado con pico e imitan los movimientos del ave.</p>"
                    "<p>Compara con las <strong>Coplas del Carnaval</strong>: versos "
                    "ingeniosos y rimados que expresan alegría, coqueteo, sátira social y "
                    "lazos comunitarios, y que se transmiten de generación en generación. "
                    "¿Qué tienen en común una danza y una copla como formas de memoria?</p>"
                ),
                "materials": "Fichas de la danza y de las coplas.",
                "heritage_item_title": "Danza de los Curiquingues",
            },
            {
                "title": "Trabajo de campo: registro etnográfico de una fiesta",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 100,
                "instructions": (
                    "<p><strong>Si la unidad se realiza entre diciembre y febrero</strong>, "
                    "acude a una procesión del <strong>Pase del Niño</strong> en el centro "
                    "histórico y registra:</p>"
                    "<ul>"
                    "<li>los personajes que identificas (Curiquingue, Diablo Huma, bandas de "
                    "pueblo u otros) y cómo se mueven;</li>"
                    "<li>la música y el orden de la procesión;</li>"
                    "<li>las calles por las que pasa (croquis);</li>"
                    "<li>un clip de audio o video corto, tomado desde la acera.</li>"
                    "</ul>"
                    "<p><strong>En otra época del año</strong>, recorre las calles céntricas y "
                    "entrevista (con consentimiento) a un vecino o comerciante sobre sus "
                    "recuerdos del Pase del Niño o sobre una copla de Carnaval que conozca, y "
                    "graba el audio solo si lo autoriza.</p>"
                    "<p><strong>Ética y seguridad:</strong> pide permiso antes de fotografiar "
                    "de cerca a danzantes o familias; no interrumpas la procesión ni te "
                    "cruces entre los danzantes y las bandas; en aglomeraciones, acuerda un "
                    "punto de reencuentro y vigila tus pertenencias.</p>"
                ),
                "materials": (
                    "Móvil con batería cargada, cuaderno, hoja de consentimiento para "
                    "entrevistas, ropa abrigada y para la lluvia, calzado cómodo."
                ),
                "heritage_item_title": "Pase del Niño",
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas de la fiesta, la danza y las coplas.</p>",
                "materials": "",
                "questions": [
                    # Pase del Niño
                    {
                        "question_type": "single_choice",
                        "prompt": "¿En qué periodo se celebra el Pase del Niño?",
                        "choices": [
                            {"id": "a", "text": "Entre diciembre y febrero.", "correct": True},
                            {"id": "b", "text": "En torno al 23 de septiembre.", "correct": False},
                            {"id": "c", "text": "Solo durante el Carnaval.", "correct": False},
                            {"id": "d", "text": "En Semana Santa.", "correct": False},
                        ],
                        "feedback": "La ficha del Pase del Niño indica que se celebra entre diciembre y febrero.",
                        "points": 1,
                    },
                    # Pase del Niño
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué personajes y agrupaciones acompañan las procesiones del Pase del Niño según su ficha? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "El Curiquingue.", "correct": True},
                            {"id": "b", "text": "El Diablo Huma.", "correct": True},
                            {"id": "c", "text": "Bandas de pueblo.", "correct": True},
                            {"id": "d", "text": "El enxaneta.", "correct": False},
                        ],
                        "feedback": "La ficha del Pase del Niño nombra al Curiquingue, el Diablo Huma y las bandas de pueblo; el enxaneta pertenece a los castells.",
                        "points": 1,
                    },
                    # Danza de los Curiquingues
                    {
                        "question_type": "true_false",
                        "prompt": "El curiquingue es un ave considerada sagrada por los incas y augurio de buenas cosechas.",
                        "correct_response": "true",
                        "feedback": "Así lo recoge la ficha de la Danza de los Curiquingues.",
                        "points": 1,
                    },
                    # Danza de los Curiquingues
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Cómo se caracterizan los danzantes de la Danza de los Curiquingues?",
                        "choices": [
                            {"id": "a", "text": "Visten grandes alas de colores y un tocado con pico, e imitan los movimientos del ave.", "correct": True},
                            {"id": "b", "text": "Danzan con carretillas de fuego.", "correct": False},
                            {"id": "c", "text": "Forman torres humanas.", "correct": False},
                            {"id": "d", "text": "Bailan en corro cogidos de las manos.", "correct": False},
                        ],
                        "feedback": "La ficha de la Danza de los Curiquingues describe las grandes alas de colores, el tocado con pico y la imitación del ave.",
                        "points": 1,
                    },
                    # Coplas del Carnaval
                    {
                        "question_type": "true_false",
                        "prompt": "Las coplas del Carnaval son textos que solo se conservan en archivos y ya no se cantan.",
                        "correct_response": "false",
                        "feedback": "La ficha de las Coplas del Carnaval las describe como una tradición oral viva que se canta en Carnaval y se transmite de generación en generación.",
                        "points": 1,
                    },
                    # Danza de los Curiquingues / Pase del Niño
                    {
                        "question_type": "short_answer",
                        "prompt": "¿Qué ave, presente como personaje en el Pase del Niño, da nombre a una danza ancestral andina? Responde con una palabra.",
                        "correct_response": "curiquingue",
                        "feedback": "El Curiquingue acompaña las procesiones del Pase del Niño y da nombre a la Danza de los Curiquingues, según sus fichas.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Documentar sin apropiarse",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 30,
                "instructions": (
                    "<p>Comparte en equipos el material registrado y discute: ¿qué hemos "
                    "podido documentar y qué se nos escapa? ¿Cuándo una foto o un video "
                    "ayuda a mantener viva una fiesta y cuándo la convierte en un simple "
                    "espectáculo? Como cierre, cada equipo escribe una copla de cuatro versos "
                    "sobre la experiencia.</p>"
                ),
                "materials": "Material del trabajo de campo.",
            },
        ],
    },
    # ── 5 · Modernización y cambios de uso ──────────────────────────────────
    {
        "title": "Cambios de uso: la estación, el teatro y la plaza en la Riobamba moderna",
        "key": "riobamba:cambios-de-uso",  # stable seed identity (LessonPlan.seed_key)
        "summary": (
            "Un grupo de personas adultas estudia cómo la Estación del Ferrocarril, el "
            "Teatro León y el Parque Maldonado han cambiado de función, observa y cuenta "
            "sus usos actuales en el terreno y debate entre conservar y transformar."
        ),
        "objectives": [
            "Explicar el papel de la Estación del Ferrocarril en la modernización del país a inicios del siglo XX.",
            "Reconstruir la secuencia de usos del Teatro León desde 1918 hasta hoy.",
            "Recoger y representar datos sencillos sobre el uso actual de un espacio público.",
            "Argumentar sobre la reutilización de edificios patrimoniales.",
        ],
        "subject": "Estudios Sociales / Gestión del patrimonio",
        "grade_level": "Personas adultas (grupo de visitantes)",
        "audience": "teacher",
        "pedagogical_approach": "inquiry",
        "estimated_total_minutes": 210,
        "license": _LICENSE,
        "status": "published",
        "visibility": "public",
        "curriculum_alignment": (
            "Patrimonio y ciudad — edificios y su función social (CS.2.1.4), cambios y "
            "permanencias del espacio urbano (CS.3.1.11), conservación frente al "
            "crecimiento urbano y el turismo (CS.4.3.4) y datos sobre usos de espacios "
            "públicos (M.3.4.5)."
        ),
        "standard_codes": ["CS.2.1.4", "CS.3.1.11", "CS.4.3.4", "M.3.4.5"],
        "route_title": "Paseo del Centro Histórico",
        "activities": [
            {
                "title": "Un edificio, varias vidas",
                "activity_type": "hook",
                "kind": "discussion",
                "duration_minutes": 15,
                "instructions": (
                    "<p>Pregunta al grupo por edificios de su entorno que hayan cambiado de "
                    "uso (una casa convertida en tienda, una fábrica en centro cultural…). "
                    "¿Qué se gana y qué se pierde con cada cambio?</p>"
                ),
                "materials": "Pizarra.",
            },
            {
                "title": "La Estación del Ferrocarril",
                "activity_type": "explore",
                "kind": "content",
                "duration_minutes": 20,
                "instructions": (
                    "<p>Lee la ficha de la <strong>Estación del Ferrocarril</strong>: "
                    "inaugurada el 1 de enero de 1925, fue parada clave del ferrocarril "
                    "transandino que unió la costa con la sierra y es símbolo de la "
                    "modernización del país a inicios del siglo XX. Hoy el complejo alberga "
                    "un museo del tren.</p>"
                    "<p>Anota en una línea del tiempo su uso original y su uso actual.</p>"
                ),
                "materials": "Ficha de la estación; plantilla de línea del tiempo.",
                "heritage_item_title": "Estación del Ferrocarril",
            },
            {
                "title": "El Teatro León y la antigua Plaza Mayor",
                "activity_type": "explain",
                "kind": "content",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Completa la línea del tiempo con el <strong>Teatro León</strong>, de "
                    "arquitectura neoclásica y frente al Parque Sucre: construido desde 1918 "
                    "como residencia de la familia León Romero, abrió como teatro en 1929, fue "
                    "restaurado y reinaugurado en 2021 y hoy es sede de la Orquesta Sinfónica "
                    "Municipal.</p>"
                    "<p>Añade el <strong>Parque Maldonado</strong>, antigua Plaza Mayor y "
                    "primera plaza planificada de la ciudad, que hoy sirve como punto de "
                    "encuentro central y escenario de actividades cívicas.</p>"
                ),
                "materials": "Fichas del teatro y del parque; recurso 'Guía de lectura del patrimonio arquitectónico'.",
                "heritage_item_title": "Teatro León",
                "resource_title": _RES_GUIA,
            },
            {
                "title": "Trabajo de campo: observar y contar usos",
                "activity_type": "practice",
                "kind": "field_task",
                "duration_minutes": 110,
                "instructions": (
                    "<p>Visita tres lugares del <strong>«Paseo del Centro Histórico»</strong>: "
                    "la <strong>Estación del Ferrocarril</strong> (Av. Daniel León Borja y "
                    "Carabobo), el <strong>Teatro León</strong> (Primera Constituyente y "
                    "España) y el <strong>Parque Maldonado</strong>. En cada uno:</p>"
                    "<ol>"
                    "<li><strong>Observa</strong> qué señales muestran su uso actual "
                    "(rótulos, accesos, horarios, mobiliario) y fotografíalas.</li>"
                    "<li><strong>Cuenta</strong> durante 10 minutos cuántas personas entran, "
                    "pasan o permanecen, y clasifícalas por actividad (paso, descanso, "
                    "visita, comercio, otra).</li>"
                    "<li><strong>Anota</strong> una huella del uso anterior que puedas "
                    "reconocer, o indica que no la encuentras.</li>"
                    "</ol>"
                    "<p><strong>Seguridad:</strong> algunas aceras del recorrido son "
                    "estrechas; haz el conteo desde un punto que no bloquee el paso, cruza por "
                    "los pasos peatonales y no fotografíes de cerca a personas sin su "
                    "permiso.</p>"
                ),
                "materials": "Ficha de conteo, reloj o cronómetro, móvil o cámara, lápiz, calzado cómodo.",
                "heritage_item_title": "Estación del Ferrocarril",
            },
            {
                "title": "Comprobamos lo aprendido",
                "activity_type": "assess",
                "kind": "quiz",
                "duration_minutes": 15,
                "instructions": "<p>Responde a partir de las fichas de la estación, el teatro y el parque.</p>",
                "materials": "",
                "questions": [
                    # Estación del Ferrocarril
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Qué unió el ferrocarril transandino del que la Estación de Riobamba fue parada clave?",
                        "choices": [
                            {"id": "a", "text": "La costa con la sierra.", "correct": True},
                            {"id": "b", "text": "Riobamba con la laguna de Colta únicamente.", "correct": False},
                            {"id": "c", "text": "El centro histórico con el Mercado San Francisco.", "correct": False},
                            {"id": "d", "text": "Dos barrios de Riobamba.", "correct": False},
                        ],
                        "feedback": "La ficha de la Estación del Ferrocarril dice que fue parada clave del ferrocarril transandino que unió la costa con la sierra.",
                        "points": 1,
                    },
                    # Estación del Ferrocarril
                    {
                        "question_type": "true_false",
                        "prompt": "El complejo de la Estación del Ferrocarril alberga hoy un museo del tren.",
                        "correct_response": "true",
                        "feedback": "Según la ficha de la Estación del Ferrocarril, el complejo alberga hoy un museo del tren.",
                        "points": 1,
                    },
                    # Teatro León
                    {
                        "question_type": "multiple_choice",
                        "prompt": "¿Qué afirmaciones sobre el Teatro León recoge su ficha? Marca todas las opciones correctas.",
                        "choices": [
                            {"id": "a", "text": "Es de arquitectura neoclásica.", "correct": True},
                            {"id": "b", "text": "Está frente al Parque Sucre.", "correct": True},
                            {"id": "c", "text": "Es sede de la Orquesta Sinfónica Municipal de Riobamba.", "correct": True},
                            {"id": "d", "text": "Alberga el museo del tren.", "correct": False},
                        ],
                        "feedback": "La ficha del Teatro León recoge su estilo neoclásico, su ubicación frente al Parque Sucre y la sede de la Orquesta Sinfónica Municipal; el museo del tren está en la estación.",
                        "points": 1,
                    },
                    # Teatro León
                    {
                        "question_type": "true_false",
                        "prompt": "El Teatro León abrió como teatro en 1918.",
                        "correct_response": "false",
                        "feedback": "Según su ficha, el edificio se construyó desde 1918 como residencia de la familia León Romero y abrió como teatro en 1929.",
                        "points": 1,
                    },
                    # Teatro León
                    {
                        "question_type": "short_answer",
                        "prompt": "¿En qué año se reinauguró el Teatro León tras su restauración? Escribe solo el número.",
                        "correct_response": "2021",
                        "feedback": "La ficha del Teatro León indica que fue restaurado y reinaugurado en 2021.",
                        "points": 1,
                    },
                    # Parque Maldonado
                    {
                        "question_type": "single_choice",
                        "prompt": "¿Cuál era el nombre antiguo del Parque Maldonado?",
                        "choices": [
                            {"id": "a", "text": "Plaza Mayor.", "correct": True},
                            {"id": "b", "text": "Parque Sucre.", "correct": False},
                            {"id": "c", "text": "Plaza de San Francisco.", "correct": False},
                            {"id": "d", "text": "Plaça de la Font.", "correct": False},
                        ],
                        "feedback": "La ficha del Parque Maldonado lo presenta como la antigua Plaza Mayor, primera plaza planificada de la ciudad.",
                        "points": 1,
                    },
                ],
            },
            {
                "title": "Debate: ¿conservar o transformar?",
                "activity_type": "reflect",
                "kind": "discussion",
                "duration_minutes": 25,
                "instructions": (
                    "<p>Representa en un gráfico de barras los datos del conteo de cada "
                    "lugar. A partir de ellos, debate: ¿el cambio de uso ha ayudado a que "
                    "estos edificios sigan vivos? ¿Qué condiciones pondrías a un nuevo uso "
                    "para no perder su valor patrimonial?</p>"
                ),
                "materials": "Datos del conteo; papel cuadriculado u hoja de cálculo.",
            },
        ],
    },
]
