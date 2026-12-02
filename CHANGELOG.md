# Changelog

Todos los cambios notables de este proyecto se documentan en este archivo.
Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/);
versiones según [SemVer](https://semver.org/lang/es/).

## [2027-A.0] - 2026-12-02

### Agregado

- **optimizacion**: compare-opt, cadenas de if-else y desazucarar (Ola 19, QoL #1088) (`a1fc8ef`)

### Cambiado

- **analyzer**: extraer switches con AST de yutani.ts_queries y reutilizar enmascarado (`8f320fb`)
- **cli**: tomar el contrato de línea de comandos y los textos en español de yutani (N-ECO-14) (`e250d0f`)

### Corregido

- **analyzer**: la función de un switch cuando devuelve un puntero (const char *f(…)) (`416dd55`)
- **plugin**: informar a ripley la versión real de rachel (`0e4ff23`)

### Documentación

- **readme**: actualizar información de contacto (`354fbe5`)
- **readme**: códigos de salida y salida JSON en la referencia generada (N-ECO-09) (`d3b3e19`)
- **manual**: instalar desde git y no desde la ruta local del docente (N-ECO-21) (`cf38712`)
- **readme**: referencia generada de requisitos por sistema y comandos (N-ECO-09) (`cf001c7`)

### Mantenimiento

- **workflows**: actualizar actions a versiones con Node.js 24 (`d8c3e36`)
- **deps**: actualizar pin de yutani a 6e42d7ab (`cd0270e`)
- **deps**: actualizar URL de yutani a INGCOM-UNRN y agregar extra [c] (`fbecf75`)
- **optimizacion**: vectorización reconocida con -O3 (`61d185f`)
- **mypy**: tipos del paquete sin errores y exigidos en el CI (`0bd56b3`)
- **ruff**: reglas B (bugbear, sin B008) corregidas y exigidas en el CI (`73d9ccd`)
- **deps**: sube yutani a cf49348 (problemas de YAML en español) y alinea fijaciones (`35e6bf0`)
- **deps**: subir yutani a 31f79c9 (taxonomía común de hallazgos) (`1b81458`)
- **deps**: subir yutani a 4b99a42 (N-ECO-14) (`e6f02c4`)

## [0.2.0] - 2026-09-28

Primera versión con registro de cambios; lo anterior está en el historial de git.

### Agregado

- **cli**: cumplir el contrato de línea de comandos de LINEAMIENTOS §3.2 (N-ECO-04) (`2e79f58`)

### Documentación

- agregar el texto de la licencia GPL-3.0-or-later que declara pyproject (N-ECO-06) (`5bed066`)
- incorporar manual de uso integral y referencia tecnica (rachel) (`9968f36`)

### Mantenimiento

- **calidad**: verificar errores de Python y dependencias vulnerables (N-ECO-08, N-ECO-13) (`95aae38`)
