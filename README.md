# Escáner en la nube (GitHub Pages, gratis)

Cada 30 minutos (lun-vie, horario de mercado) GitHub ejecuta `escaner_indices.py`,
genera `docs/data.json` y publica la web `docs/index.html`. No hay servidor que mantener.

## Pasos (una sola vez)
1. Crea una cuenta en github.com y un repositorio nuevo, por ejemplo `escaner` (público; las Pages gratuitas lo requieren).
2. Sube TODO el contenido de esta carpeta (incluida la carpeta oculta `.github`) a la rama `main`.
   Con la web: "Add file → Upload files" arrastrando la carpeta; revisa que `.github/workflows/actualizar.yml` aparezca.
3. En el repositorio: Settings → Pages → Source: **GitHub Actions**.
4. Pestaña Actions → "Actualizar escáner" → **Run workflow** (la primera vez, manual).
5. Tu web queda en `https://TU-USUARIO.github.io/escaner/`.

## Notas
- GitHub puede retrasar las ejecuciones programadas unos minutos y las pausa si el repo está 60 días sin actividad.
- Si ForexFactory o Google News bloquean las IP de GitHub, ese bloque saldrá "sin datos" y el resto sigue funcionando.
- Los pesos no están calibrados. No es asesoramiento financiero.
