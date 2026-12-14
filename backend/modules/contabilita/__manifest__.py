"""
Manifest of the Contabilità module (docs/superpowers/specs/2026-12-13-contabilita-design.md).

Optional module: accounts, partite (expected receipts and payments) with shares per soggetto,
manual movements matched to partite. It is the gestore of the economic obligations exposed by
the other modules (contract in app.core.platform_services.obbligazioni); no module depends on it.
"""

manifest = {
    "name": "Contabilità",
    "technical_name": "contabilita",
    "version": "2026121402",
    "module_short_code": "cont",
    "schema_target": "tenant",
    "migrations_path": "migrations/versions",
    "seeds_path": "seeds",
    "author": "Modstack Team",
    "sequence": 70,

    "dependencies": ["anagrafica_italiana", "immobili"],

    "endpoints": {
        "register": "seeds:seed_public",
        "install": "seeds:seed_tenant",
        "post_sync": ":post_sync",
    },

    # The module that records the payments of the obligations of the other modules.
    "gestore_obbligazioni": "contabilita.integrazione:ricevi",

    "tenant_tables": [
        "cont_voci",
        "cont_conti",
        "cont_conti_intestatari",
        "cont_partite",
        "cont_partite_beni",
        "cont_partite_quote",
        "cont_movimenti",
        "cont_abbinamenti",
    ],
    "public_tables": [],
    "override_tables_ddl": {},

    "api_prefix": "/api/v1",

    "permissions": [
        {"name": "contabilita.view", "description": "Vedere conti, partite e movimenti"},
        {"name": "contabilita.create", "description": "Creare conti, partite e registrare incassi e pagamenti"},
        {"name": "contabilita.edit", "description": "Modificare conti e partite, riallineare con i moduli"},
        {"name": "contabilita.delete", "description": "Eliminare conti e movimenti"},
    ],

    "menu_items": [
        {"id": "contabilita.partite", "label": "Partite", "icon": "receipt", "path": "/contabilita/partite",
         "required_permission": "contabilita.view", "order_index": 70},
        {"id": "contabilita.conti", "label": "Conti", "icon": "building-columns", "path": "/contabilita/conti",
         "required_permission": "contabilita.view", "order_index": 71},
    ],
}
