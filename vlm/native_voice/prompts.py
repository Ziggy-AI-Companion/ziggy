"""Deterministic local speech for an active incident. No model or network call."""
from safety import UNANSWERED_ALERT

SPANISH = {
    "Are you okay?": "¿Estás bien?",
    "Are you comfortable?": "¿Te sientes bien?",
    "Are you okay? Do you need help?": "¿Estás bien? ¿Necesitas ayuda?",
    "I heard you. Before we continue, please tell me if you are okay or need help.":
        "Te escuché. Antes de continuar, dime si estás bien o necesitas ayuda.",
    "Local test alert. A safety hazard needs attention. Are you okay? No one has been contacted.":
        "Alerta de prueba. Hay un posible peligro. ¿Estás bien? No se ha contactado a nadie.",
    "Test alert: simulating an emergency call because you requested help. No call is being placed.":
        "Alerta de prueba. Pediste ayuda. Esto es una simulación. No se está haciendo ninguna llamada.",
    UNANSWERED_ALERT:
        "Alerta de prueba. No pude confirmar que estés bien. No se está haciendo ninguna llamada. Dime si estás bien o necesitas ayuda.",
}


def check_in(text, locale):
    if locale.startswith("es") and text in SPANISH:
        return SPANISH[text], "es_ES"
    return text, "en_US"
