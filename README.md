# RW Pseudonimizator

Desktopowa aplikacja do pseudonimizacji materiałów wideo i audio (MP4, MOV, MP3): rozmywa twarze
i zagłusza sygnałem „beep” wypowiadane dane wrażliwe, pomijając zarejestrowanych reporterów.
Całe przetwarzanie odbywa się lokalnie. Projekt zaliczeniowy (Inżynieria Oprogramowania).

- Zasady pracy (agenci AI i ludzie): [AGENTS.md](AGENTS.md)
- Zadania, decyzje i Definition of Done: [TODO.md](TODO.md)
- Zakres obu tygodni, obsługa aplikacji i testy: [docs/M1.md](docs/M1.md)
- Licencje zależności i modeli: [docs/LICENSES.md](docs/LICENSES.md)
- Stan względem planu: [docs/DEVIATIONS.md](docs/DEVIATIONS.md)

## Szybki start (Windows 11, PowerShell)

Wymagane: [uv](https://docs.astral.sh/uv/), Node.js 22+, pnpm.

```powershell
cd engine; uv sync; uv run rw-models fetch      # silnik + modele (weryfikacja SHA-256)
cd ..\apps\desktop; pnpm install; pnpm dev      # aplikacja; silnik startuje automatycznie
```

## Sprawdzenie całości (przed każdym commitem)

```powershell
powershell -ExecutionPolicy Bypass -File scripts/check.ps1
```

## Struktura

```
apps/desktop/   Electron + React (interfejs po polsku)
engine/         silnik przetwarzania (Python 3.12, FastAPI)
models/         manifest modeli (wagi poza repozytorium)
docs/           dokumentacja
scripts/        skrypty developerskie
```
