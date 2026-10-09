"""
The platform's xAPI profile: the verbs, activity types and extensions its
statements use. Standard ADL / ActivityStreams IRIs where one fits; platform
IRIs under XAPI_IRI_BASE otherwise. Keep this list as the documentation of
what the data means — the export's codebook is generated from it.
"""

from django.conf import settings

BASE = getattr(settings, 'XAPI_IRI_BASE', 'https://heritageplatform.ddns.net/xapi').rstrip('/')

XAPI_VERSION = '1.0.3'

VERBS = {
    'experienced': ('http://adlnet.gov/expapi/verbs/experienced', 'Viewed a heritage item, unit or block'),
    'attempted': ('http://adlnet.gov/expapi/verbs/attempted', 'Started a unit or quiz'),
    'answered': ('http://adlnet.gov/expapi/verbs/answered', 'Answered a question'),
    'completed': ('http://adlnet.gov/expapi/verbs/completed', 'Finished a unit, quiz or route'),
    'passed': ('http://adlnet.gov/expapi/verbs/passed', 'Reached the pass mark'),
    'failed': ('http://adlnet.gov/expapi/verbs/failed', 'Did not reach the pass mark'),
    'arrived': (f'{BASE}/verbs/arrived', 'Checked in at a route stop'),
    'submitted': (f'{BASE}/verbs/submitted', 'Submitted field evidence or a contribution'),
    'searched': (f'{BASE}/verbs/searched', 'Searched the catalogue'),
    'used-ai': (f'{BASE}/verbs/used-ai', 'Used an AI assistant'),
    'voided': ('http://adlnet.gov/expapi/verbs/voided', 'Voids an earlier statement (xAPI)'),
}

ACTIVITY_TYPES = {
    'heritage-item': f'{BASE}/activities/heritage-item',
    'route': f'{BASE}/activities/route',
    'route-stop': f'{BASE}/activities/route-stop',
    'unit': 'http://adlnet.gov/expapi/activities/lesson',
    'question': 'http://adlnet.gov/expapi/activities/cmi.interaction',
    'campaign': f'{BASE}/activities/campaign',
    'unit-activity': f'{BASE}/activities/unit-activity',
    'catalogue': f'{BASE}/activities/catalogue',
}

EXTENSIONS = {
    'city': (f'{BASE}/extensions/city', 'City slug where it happened'),
    'parish': (f'{BASE}/extensions/parish', 'Parish id'),
    'unit': (f'{BASE}/extensions/unit', 'Learning unit id'),
    'block': (f'{BASE}/extensions/block', 'Unit block id'),
    'study': (f'{BASE}/extensions/study', 'Study id the statement is reported for'),
}

VOIDED = VERBS['voided'][0]
CITY_EXTENSION = EXTENSIONS['city'][0]
STUDY_EXTENSION = EXTENSIONS['study'][0]
# Never stored (stripped on ingest): legacy carrier of the package participant token.
PARTICIPANT_TOKEN_EXTENSION = f'{BASE}/extensions/participant-token'
PARTICIPANT_TOKEN_HEADER = 'HTTP_X_HP_PARTICIPANT_TOKEN'
ACCOUNT_HOMEPAGE = f'{BASE}/participants'
