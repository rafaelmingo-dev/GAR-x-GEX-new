"""Discover assets from the instrument/option relationship, never manufacture market rows."""
def configure_universe(gex,garch,metadata):
    assets=sorted(set(metadata.get('assets',[])))
    for code in assets:
        info=gex.ASSET_INFO.get(code,{})
        garch.ATIVOS.setdefault(code,{'nome':info.get('empresa',code),'setor':info.get('setor','Não informado'),'mercado':'B3','moeda':'BRL'})
    gex.ASSETS=assets
    gex.DISPLAY_ASSETS=assets+['BTC-USD']
    return assets
