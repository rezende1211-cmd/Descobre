"""Ícones simples (traço de 1,6 px, 24x24) usados no menu e nos cards."""
from markupsafe import Markup

ICONES = {
    "logo": '<rect x="3" y="13" width="3.5" height="8" rx="1"/><rect x="9" y="9" width="3.5" height="12" rx="1"/><rect x="15" y="5" width="3.5" height="16" rx="1"/><path d="m3 8 6-4 5 3 7-5"/>',
    "grade": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "setas": '<path d="M4 8h14m-3-3 3 3-3 3M20 16H6m3-3-3 3 3 3"/>',
    "pasta": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M3 13h18"/>',
    "pizza": '<path d="M12 3a9 9 0 1 0 9 9h-9z"/><path d="M15 3.5A9 9 0 0 1 20.5 9H15z"/>',
    "alvo": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
    "relatorio": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 17v-3M12 17v-6M15 17v-4"/>',
    "assistente": '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 4.5V8M9 13v1.5M15 13v1.5"/><circle cx="12" cy="3.5" r="1"/>',
    "engrenagem": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/>',
    "carteira": '<rect x="3" y="6" width="18" height="14" rx="3"/><path d="M3 10h18M16 15h2"/>',
    "subida": '<path d="M12 19V5m-6 6 6-6 6 6"/>',
    "descida": '<path d="M12 5v14m-6-6 6 6 6-6"/>',
    "tendencia": '<path d="m3 17 6-6 4 4 8-8M15 7h6v6"/>',
    "alerta": '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4.5M12 17.5v.1"/>',
    "ok": '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16 9.5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.1"/>',
}


def icone(nome, classe="icone"):
    return Markup(f'<svg class="{classe}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                  f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" '
                  f'aria-hidden="true" focusable="false">{ICONES[nome]}</svg>')
