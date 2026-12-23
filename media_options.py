"""Validation partagée des réglages avancés non destructifs."""

# Valeurs historiques, conservées pour les installations existantes.
NETWORK_DEFAULTS = {'timeout_seconds': 30, 'download_retries': 10, 'fragment_workers': 8}
NETWORK_BOUNDS = {'timeout_seconds': (5, 300), 'download_retries': (0, 20), 'fragment_workers': (1, 8)}
NETWORK_LABELS = {'timeout_seconds': 'Délai réseau', 'download_retries': 'Nouvelles tentatives',
                  'fragment_workers': 'Fragments simultanés'}
GROUPING_LABELS = {'none': 'Aucun sous-dossier', 'type': 'Sous-dossiers Audio et Videos'}


def validate_network_options(values):
    """Rejette toute valeur invalide avant écriture ou construction des options."""
    result = {}
    for key, default in NETWORK_DEFAULTS.items():
        value = values.get(key, default)
        text = str(value)
        low, high = NETWORK_BOUNDS[key]
        if isinstance(value, bool) or not text.isascii() or not text.isdigit() or not low <= int(text) <= high:
            raise ValueError(f'{NETWORK_LABELS[key]} : choisissez un entier entre {low} et {high}.')
        result[key] = int(text)
    return result


def load_network_options(config):
    """Repli champ par champ si un ancien fichier contient des valeurs invalides."""
    result = {}
    for key, default in NETWORK_DEFAULTS.items():
        try:
            result[key] = validate_network_options({key: config.get(key, default)})[key]
        except (TypeError, ValueError):
            result[key] = default
    return result


def load_grouping(config):
    value = config.get('folder_grouping', 'none')
    return value if isinstance(value, str) and value in GROUPING_LABELS else 'none'


def load_notification_options(config):
    """Le son historique reste actif, la fenêtre facultative est désactivée."""
    defaults = {'completion_sound': True, 'completion_popup': False}
    return {key: value if type(value := config.get(key, default)) is bool else default
            for key, default in defaults.items()}
