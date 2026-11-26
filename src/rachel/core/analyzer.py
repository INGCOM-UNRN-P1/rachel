"""Motor de desensamblado y análisis de estructuras de control en RACHEL."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from rachel.core.masking import enmascarar_no_codigo
from rachel.core.models import CasoSwitch, EstructuraControl, ReporteEstructuras


def _nombre_fn_ast(sw_node) -> str:
    actual = sw_node.parent
    while actual is not None:
        if actual.type == "function_definition":
            decl = actual.child_by_field_name("declarator")
            while decl is not None:
                if decl.type == "identifier":
                    return (decl.text or b"").decode("utf-8", errors="replace")
                decl = decl.child_by_field_name("declarator")
        actual = actual.parent
    return "main"


def _extraer_switches_ast(contenido_original: str) -> Optional[List[EstructuraControl]]:
    try:
        from yutani.ts_queries import ejecutar_consulta, parsear_c, texto_nodo
    except ImportError:
        return None

    raiz = parsear_c(contenido_original, filtrar_if0=True)
    matches = ejecutar_consulta(raiz, "(switch_statement) @sw")
    estructuras: List[EstructuraControl] = []
    vistos: set[tuple[int, int]] = set()

    for match in matches:
        for sw in match.get("sw", []):
            clave = (sw.start_byte, sw.end_byte)
            if clave in vistos:
                continue
            vistos.add(clave)

            cond_node = sw.child_by_field_name("condition")
            body_node = sw.child_by_field_name("body")
            cond_txt = texto_nodo(cond_node).strip()
            if cond_txt.startswith("(") and cond_txt.endswith(")"):
                cond_txt = cond_txt[1:-1].strip()

            line_start = sw.start_point.row + 1
            line_end = sw.end_point.row + 1
            cuerpo_original = texto_nodo(sw)

            casos: List[CasoSwitch] = []
            valores_numericos: List[int] = []
            if body_node is not None:
                for hijo in body_node.children:
                    if hijo.type != "case_statement":
                        continue
                    val_node = hijo.child_by_field_name("value")
                    es_def = val_node is None
                    etiqueta = "default" if es_def else texto_nodo(val_node).strip()
                    casos.append(CasoSwitch(
                        etiqueta=etiqueta,
                        linea=hijo.start_point.row + 1,
                        es_default=es_def,
                    ))
                    if not es_def:
                        try:
                            valores_numericos.append(int(etiqueta, 0))
                        except Exception:
                            pass

            densidad = 1.0
            if len(valores_numericos) >= 2:
                rango = max(valores_numericos) - min(valores_numericos) + 1
                densidad = len(valores_numericos) / rango if rango > 0 else 1.0

            if len(casos) >= 4 and densidad >= 0.5:
                estrategia = "jump_table"
                explicacion = (
                    f"El switch posee {len(casos)} casos con alta densidad ({densidad:.2f}). "
                    "GCC genera típicamente una Tabla de Saltos (Jump Table) en .rodata con costo O(1)."
                )
            elif len(casos) >= 5:
                estrategia = "binary_tree_cmp"
                explicacion = (
                    f"El switch posee casos dispersos (densidad {densidad:.2f}). "
                    "GCC genera un Árbol Binario de Comparaciones sucesivas con costo O(log N)."
                )
            else:
                estrategia = "sequential_cmp"
                explicacion = (
                    f"El switch posee pocos casos ({len(casos)}). "
                    "GCC genera comparaciones secuenciales directas con costo O(N)."
                )

            estructuras.append(EstructuraControl(
                tipo="switch",
                funcion=_nombre_fn_ast(sw),
                linea_inicio=line_start,
                linea_fin=line_end,
                codigo_fuente=cuerpo_original,
                casos=casos,
                estrategia_compilacion=estrategia,
                densidad_casos=densidad,
                diagrama_mermaid=_generar_mermaid_switch(casos, cond_txt),
                explicacion_pedagogica=explicacion,
            ))

    estructuras.sort(key=lambda e: e.linea_inicio)
    return estructuras


def extraer_switches_c(
    contenido: str,
    ruta_archivo: Path,
    contenido_original: Optional[str] = None,
) -> List[EstructuraControl]:
    """Extrae bloques switch definidos en el código C mediante AST Tree-sitter o fallback regex."""
    if contenido_original is None:
        contenido_original = contenido
    ast_res = _extraer_switches_ast(contenido_original)
    if ast_res is not None:
        return ast_res
    patron_switch = re.compile(r"^\s*switch\s*\(([^)]+)\)\s*\{", re.MULTILINE)
    estructuras = []

    for m in patron_switch.finditer(contenido):
        start_pos = m.end() - 1
        line_start = contenido[:m.start()].count("\n") + 1

        # Balancear llaves del bloque switch
        brace_count = 0
        end_pos = start_pos
        for i in range(start_pos, len(contenido)):
            if contenido[i] == '{':
                brace_count += 1
            elif contenido[i] == '}':
                brace_count -= 1
                if brace_count == 0:
                    end_pos = i
                    break

        cuerpo = contenido[m.start():end_pos + 1]
        cuerpo_original = contenido_original[m.start():end_pos + 1]
        line_end = contenido[:end_pos].count("\n") + 1

        # Extraer casos
        casos = []
        re_case = re.compile(r"\b(case\s+([^:]+)|default)\s*:", re.MULTILINE)
        valores_numericos = []

        for cm in re_case.finditer(cuerpo):
            etiqueta = cm.group(2).strip() if cm.group(2) else "default"
            linea_caso = line_start + cuerpo[:cm.start()].count("\n")
            es_def = (cm.group(1) == "default")

            casos.append(CasoSwitch(
                etiqueta=etiqueta,
                linea=linea_caso,
                es_default=es_def,
            ))

            # Intentar parsear número
            try:
                val_num = int(etiqueta, 0)
                valores_numericos.append(val_num)
            except Exception:
                pass

        # Calcular densidad de casos
        densidad = 1.0
        if len(valores_numericos) >= 2:
            rango = max(valores_numericos) - min(valores_numericos) + 1
            densidad = len(valores_numericos) / rango if rango > 0 else 1.0

        # Heurística preliminar
        if len(casos) >= 4 and densidad >= 0.5:
            estrategia = "jump_table"
            explicacion = (
                f"El switch posee {len(casos)} casos con alta densidad ({densidad:.2f}). "
                "GCC genera típicamente una Tabla de Saltos (Jump Table) en .rodata con costo O(1)."
            )
        elif len(casos) >= 5:
            estrategia = "binary_tree_cmp"
            explicacion = (
                f"El switch posee casos dispersos (densidad {densidad:.2f}). "
                "GCC genera un Árbol Binario de Comparaciones sucesivas con costo O(log N)."
            )
        else:
            estrategia = "sequential_cmp"
            explicacion = (
                f"El switch posee pocos casos ({len(casos)}). "
                "GCC genera comparaciones secuenciales directas con costo O(N)."
            )

        # Generar diagrama Mermaid
        diagrama = _generar_mermaid_switch(casos, m.group(1).strip())

        estructuras.append(EstructuraControl(
            tipo="switch",
            funcion=_buscar_nombre_funcion_envolvente(contenido, m.start()),
            linea_inicio=line_start,
            linea_fin=line_end,
            codigo_fuente=cuerpo_original,
            casos=casos,
            estrategia_compilacion=estrategia,
            densidad_casos=densidad,
            diagrama_mermaid=diagrama,
            explicacion_pedagogica=explicacion,
        ))

    return estructuras


def _buscar_nombre_funcion_envolvente(contenido: str, pos: int) -> str:
    """Busca el nombre de la función que contiene la posición pos."""
    texto_previo = contenido[:pos]
    # `const char *dia(int d)`: el `*` puede ir pegado al nombre (antes se tomaba la función anterior).
    re_fn = re.compile(r"^\s*(?:[a-zA-Z0-9_*]+\s+)+\**([a-zA-Z_][a-zA-Z0-9_]*)\s*\([^)]*\)\s*\{", re.MULTILINE)
    matches = list(re_fn.finditer(texto_previo))
    if matches:
        return matches[-1].group(1)
    return "main"


def _generar_mermaid_switch(casos: List[CasoSwitch], condicion: str) -> str:
    """Genera diagrama de flujo Mermaid para el switch."""
    lineas = ["graph TD", f'    start["switch ({condicion})"]']
    for idx, c in enumerate(casos, 1):
        lbl = f"case {c.etiqueta}" if not c.es_default else "default"
        lineas.append(f'    start -->|{lbl}| node_{idx}["Acción ({lbl})"]')
    return "\n".join(lineas)


_OPT_VALIDOS = ("-O0", "-O1", "-O2", "-O3", "-Os", "-Og", "-Ofast")


def validar_opt_level(opt_level: str) -> str:
    """Acepta solo niveles de optimización de GCC; evita inyectar flags arbitrarios."""
    if opt_level not in _OPT_VALIDOS:
        raise ValueError(
            f"Nivel de optimización inválido: {opt_level!r}. Usá uno de: {', '.join(_OPT_VALIDOS)}."
        )
    return opt_level


def analizar_assembly_real(
    archivo_c: Path,
    opt_level: str = "-O2",
) -> List[str]:
    """Compila con GCC (o Clang) -S y extrae las instrucciones assembly del archivo.

    Si no hay ningún compilador disponible, o la compilación falla, se degrada
    devolviendo una lista vacía: el análisis estático preliminar del switch
    sigue siendo válido y no tiene por qué caerse con un traceback.
    """
    validar_opt_level(opt_level)
    compilador = shutil.which("gcc") or shutil.which("clang")
    if not compilador:
        return []

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_s = Path(tmp_dir) / "out.s"
        cmd = [compilador, "-S", opt_level, "-std=c11", str(archivo_c.resolve()), "-o", str(tmp_s)]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return []
        if res.returncode == 0 and tmp_s.is_file():
            lineas = tmp_s.read_text(encoding="utf-8", errors="replace").splitlines()
            # Filtrar directivas de depuración pesadas
            return [l.strip() for l in lineas if l.strip() and not l.strip().startswith((".cfi_", ".file", ".ident"))]
    return []


def extraer_assembly_de_funcion(asm_lines: List[str], nombre: str) -> List[str]:
    """Aísla el assembly de UNA función: desde su etiqueta hasta su `.size`.

    Antes cada switch recibía las primeras 25 líneas del assembly del archivo
    COMPLETO (cabecera `.text`, `.globl main`...), idénticas para todos, que no
    tenían nada que ver con el switch analizado; y la detección de tabla de
    saltos miraba el archivo entero, de modo que un `jmp *` de otra función
    confirmaba el switch de esta.
    """
    bloque: List[str] = []
    dentro = False
    for linea in asm_lines:
        if not dentro:
            if linea == f"{nombre}:":
                dentro = True
                bloque.append(linea)
            continue
        if linea.startswith((f".size\t{nombre},", f".size {nombre},")):
            break
        bloque.append(linea)
    return bloque


def _es_salto_condicional(linea: str) -> bool:
    partes = linea.split()
    return bool(partes) and partes[0].startswith("j") and partes[0] != "jmp"


def _refutar_o_confirmar(s: EstructuraControl, asm_fn: List[str], opt_level: str) -> None:
    """Contrasta la predicción por densidad con el assembly real de la función.

    La heurística (>= 4 casos y densidad >= 0,5 => tabla de saltos) solo se *confirmaba*:
    si el assembly no tenía `jmp *`, la predicción quedaba intacta y el estudiante leía
    "Tabla de Saltos O(1)" sobre un switch que GCC había convertido en aritmética (`lea` +
    `cmov`). Ahora el assembly manda: un salto indirecto confirma la tabla; ningún salto
    en absoluto es "resuelto sin saltos"; y una tabla prevista que GCC no generó se degrada
    a la estrategia de comparaciones que corresponde.
    """
    tiene_tabla = any("jmp\t*" in l or "jmp *" in l for l in asm_fn)
    if tiene_tabla:
        s.estrategia_compilacion = "jump_table"
        s.explicacion_pedagogica = (
            f"Verificado por GCC ({opt_level}): Se generó una Tabla de Saltos (Jump Table) en memoria .rodata. "
            "El salto se realiza en tiempo constante O(1) indexando un puntero indirecto."
        )
        return

    saltos_condicionales = sum(1 for l in asm_fn if _es_salto_condicional(l))
    if saltos_condicionales == 0:
        s.estrategia_compilacion = "sin_saltos"
        s.explicacion_pedagogica = (
            f"Verificado por GCC ({opt_level}): el compilador resolvió este switch SIN ninguna instrucción de "
            "salto, con aritmética (`lea`, `add`) y selección condicional (`cmov`, `set`). El costo es constante "
            "O(1), pero no hay tabla de saltos: es una optimización más agresiva que la que predice la densidad."
        )
        return

    if s.estrategia_compilacion == "jump_table":
        s.estrategia_compilacion = "binary_tree_cmp" if len(s.casos) >= 5 else "sequential_cmp"
        s.explicacion_pedagogica = (
            f"La densidad de los casos ({s.densidad_casos:.2f}) haría prever una Tabla de Saltos, pero el assembly "
            f"real de GCC ({opt_level}) no tiene ningún salto indirecto: se resolvió con {saltos_condicionales} "
            "saltos condicionales. La densidad es una heurística; lo que decide el compilador es lo que vale."
        )


def analizar_archivo_c(
    archivo: Path,
    opt_level: str = "-O2",
) -> ReporteEstructuras:
    """Analiza todas las estructuras de control y desensambla el archivo C."""
    archivo = Path(archivo)
    if not archivo.is_file():
        raise FileNotFoundError(f"No se encontró el archivo: {archivo}")

    contenido = archivo.read_text(encoding="utf-8")
    # Los comentarios, literales y bloques `#if 0` se blanquean antes de buscar
    # `switch` con expresiones regulares: si no, un switch comentado se analiza
    # como código real y hasta dispara una compilación para "refinarlo".
    switches = extraer_switches_c(enmascarar_no_codigo(contenido), archivo, contenido)

    # Si hay switches, intentar refinar con el assembly real
    if switches:
        asm_lines = analizar_assembly_real(archivo, opt_level=opt_level)
        if asm_lines:
            for s in switches:
                asm_fn = extraer_assembly_de_funcion(asm_lines, s.funcion)
                if not asm_fn:
                    # La función no aparece como símbolo propio (p. ej. `static`
                    # inlineada): no se afirma nada sobre su assembly.
                    s.instrucciones_assembly = []
                    s.explicacion_pedagogica += (
                        " (No se pudo aislar el assembly de esta función; es probable que el compilador"
                        " la haya incorporado a su llamador.)"
                    )
                    continue
                s.instrucciones_assembly = [l for l in asm_fn if not l.startswith(".LFB")][:25]
                s.verificado_con_assembly = True
                _refutar_o_confirmar(s, asm_fn, opt_level)

    from rachel.core.optimizacion import evaluar_cadenas

    return ReporteEstructuras(
        archivo=archivo,
        estructuras=switches,
        cadenas_if=evaluar_cadenas(archivo, opt_level),
    )
