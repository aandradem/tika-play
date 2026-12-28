name: Atualizar Tika Play
on:
  schedule:
    - cron: "0 */6 * * *"
  workflow_dispatch:
    inputs:
      modo:
        description: "completo ou aovivo"
        default: "completo"

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - name: Rodar pipeline
        env:
          XTREAM_ACCOUNTS_JSON: ${{ secrets.XTREAM_ACCOUNTS_JSON }}
          NOVAS_LISTAS_PAINEL: ${{ vars.NOVAS_LISTAS_PAINEL }}
        run: |
          if [ "${{ inputs.modo }}" = "aovivo" ]; then
            python scripts/gerar_tika_play.py --aovivo
          else
            python scripts/gerar_tika_play.py
          fi
          python scripts/validar_catalogo.py
