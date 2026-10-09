"""Privacy notice (Spanish), served by GET /api/v1/legal/privacy/.

It describes what THIS software does (checked against the code: research
pseudonyms, consent, EXIF stripping, private evidence storage, AI provider,
local transcription, data export and deletion). It is a technical basis, not
legal advice: the data controller must review it, complete the controller's
identity (PRIVACY_CONTROLLER_NAME / PRIVACY_CONTACT_EMAIL) and the legal
bases, and bump VERSION when it changes.
"""

VERSION = '2026-10-v2'
UPDATED_AT = '2026-10-09'

SECTIONS = [
    {
        'id': 'responsable',
        'title': 'Quién trata tus datos',
        'body_markdown': (
            'El responsable del tratamiento es **{controller}**. Puedes escribir a **{contact}** para cualquier '
            'cuestión sobre tus datos.\n\n'
            'Este texto describe cómo funciona la plataforma. Se aplican el Reglamento General de Protección '
            'de Datos (RGPD, Unión Europea) y la Ley Orgánica de Protección de Datos Personales de Ecuador '
            '(LOPDP), según la ciudad y la persona usuaria.'
        ),
    },
    {
        'id': 'datos',
        'title': 'Qué datos guardamos',
        'body_markdown': (
            '- **Cuenta:** correo electrónico, nombre visible, idioma y preferencias.\n'
            '- **Aportaciones:** las fichas, fotos, audios, comentarios y rutas que envías. Toda imagen que '
            'subes (también la foto de perfil) se guarda **sin metadatos EXIF** (ubicación GPS, modelo de '
            'cámara, fecha): se vuelve a codificar al subirla, y los formatos que no se pueden limpiar no se '
            'admiten.\n'
            '- **Aprendizaje:** grupos a los que te unes, intentos y respuestas a cuestionarios y progreso '
            'en rutas.\n'
            '- **Uso de la IA:** qué asistente usaste, cuándo y cuántos *tokens*, para controlar el coste.\n'
            '- **Investigación:** solo si aceptas participar en un estudio (ver abajo).'
        ),
    },
    {
        'id': 'investigacion',
        'title': 'Participar en estudios',
        'body_markdown': (
            '- La participación es **voluntaria y solo para personas adultas**. Antes de recoger nada, la '
            'plataforma te muestra el consentimiento del estudio y guarda qué versión aceptaste.\n'
            '- Los datos del estudio se guardan con un **seudónimo** propio de cada estudio: lo que el equipo '
            'investigador analiza y exporta no lleva tu nombre ni tu correo. Si participas a través de un '
            'grupo de aprendizaje, la persona responsable del grupo te ve en su lista, como en cualquier '
            'grupo.\n'
            '- Las evidencias de campo (fotos, notas, ubicación) se guardan en un almacenamiento privado, '
            'fuera de la web pública, y solo se ven mediante enlaces firmados que caducan.\n'
            '- Lo que se publica de un estudio son **agregados**: los grupos con menos de 5 personas no se '
            'muestran, y una persona responsable del estudio aprueba cada gráfico antes de publicarlo.\n'
            '- Puedes **retirarte cuando quieras** desde «Mis estudios», y pedir que se borren tus datos del '
            'estudio.'
        ),
    },
    {
        'id': 'ia',
        'title': 'Asistentes de inteligencia artificial',
        'body_markdown': (
            '- Cuando usas un asistente (diseñar una unidad, resumir, «Pregúntale al patrimonio», proponer '
            'una ficha a partir de una foto), el texto o la foto que envías se procesa en un **proveedor '
            'externo de IA**. La plataforma lo indica en cada asistente.\n'
            '- Los asistentes trabajan con el contenido **publicado** de la ciudad. Nunca se envían datos '
            'personales de participantes de estudios. Los datos de un estudio solo se envían agregados, y '
            'solo si el consentimiento de esas personas lo permite.\n'
            '- Las grabaciones de audio se transcriben **en el propio servidor**. Al proveedor solo llega el '
            'texto, después de eliminar correos, teléfonos y números de documento.'
        ),
    },
    {
        'id': 'conservacion',
        'title': 'Cuánto tiempo',
        'body_markdown': (
            '- Los datos de tu cuenta se conservan mientras la mantengas.\n'
            '- Las aportaciones publicadas tienen licencia abierta y forman parte del catálogo público.\n'
            '- Los datos de investigación se conservan según el protocolo de cada estudio, que figura en su '
            'consentimiento.'
        ),
    },
    {
        'id': 'derechos',
        'title': 'Tus derechos',
        'body_markdown': (
            'Puedes **acceder, rectificar, oponerte, limitar el tratamiento, portar y suprimir** tus datos:\n\n'
            '- **Descargar tus datos:** en «Tus datos» obtienes un archivo ZIP con tus datos (JSON) y los '
            'archivos que subiste. Incluye tus respuestas a cuestionarios y tus datos de estudios.\n'
            '- **Eliminar tu cuenta:** también en «Tus datos». Se borran tu cuenta, tu foto de perfil, tus '
            'borradores y fichas no publicadas, los archivos que no forman parte de contenido publicado, tus '
            'intentos, tus notificaciones y tu historial de IA. Tu participación en estudios se retira y sus '
            'datos se borran. Lo ya publicado se mantiene, pero deja de mostrar tu nombre: las fichas, rutas y '
            'unidades publicadas, y las unidades que ya usan otras personas, para no borrar su trabajo. Si '
            'eres la única persona responsable de un estudio o tienes grupos con participantes, primero tienes '
            'que transferirlos.\n'
            '- Para cualquier otro derecho, escribe a **{contact}**. También puedes reclamar ante la '
            'autoridad de protección de datos de tu país.'
        ),
    },
]
