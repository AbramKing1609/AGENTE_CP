import streamlit as st
import pandas as pd
import pyperclip
from openai import OpenAI
import os
from datetime import datetime
import io
import re
from dotenv import load_dotenv
from sheets_manager import obtener_repositorio

load_dotenv()

# =========================
# FUNCIÓN PARA CARGAR EL PROMPT
# =========================
def cargar_prompt_template():
    """Carga el template del prompt desde archivo .md"""
    prompt_path = os.path.join(os.path.dirname(__file__), "prompt_generador.md")
    
    if not os.path.exists(prompt_path):
        # Fallback: prompt por defecto si no existe el archivo
        return """Eres un QA Senior Expert en BDD y Gherkin.

HISTORIA DE USUARIO:
{hu}

CRITERIOS DE ACEPTACIÓN (LISTA INDIVIDUAL):
{texto_jerarquico}

CONTEXTO:
{contexto}

CASOS HISTÓRICOS DEL REPOSITORIO:

{casos_historicos}

INSTRUCCIONES SOBRE EL REPOSITORIO:
[Instrucciones...]"""
    
    with open(prompt_path, "r", encoding="utf-8") as f:
        return f.read()

def construir_prompt(hu, texto_jerarquico, contexto, casos_historicos):
    """Construye el prompt completo reemplazando las variables"""
    template = cargar_prompt_template()
    
    # Reemplazar variables
    prompt = template.format(
        hu=hu,
        texto_jerarquico=texto_jerarquico,
        contexto=contexto if contexto.strip() else "Sin contexto adicional",
        casos_historicos=casos_historicos
    )
    
    return prompt

# =========================
# EXTRACCIÓN GENÉRICA DE CRITERIOS
# =========================
def extraer_criterios_jerarquicos(hu_texto):
    lineas = hu_texto.split("\n")
    criterios = []
    
    patron_jerarquico = re.compile(
        r"^\s*((?:\d+[\.\)])+(?:\s*(?:[a-z]|[ivx]+)[\.\)])*)\s+(.+)",
        re.IGNORECASE
    )
    
    for linea in lineas:
        linea_strip = linea.strip()
        if not linea_strip:
            continue
        
        match = patron_jerarquico.match(linea_strip)
        if match:
            jerarquia = match.group(1)
            texto = match.group(2)
            criterios.append({
                "jerarquia": jerarquia,
                "texto": texto,
                "original": linea.rstrip()
            })
        else:
            if criterios:
                criterios[-1]["texto"] += " " + linea_strip
                criterios[-1]["original"] += " " + linea_strip
    
    return criterios

def es_criterio_valido(texto):
    texto_clean = texto.lower().strip()
    
    invalidos = [
        texto_clean.endswith(':'),
        texto_clean.endswith('para'),
        texto_clean.endswith('de'),
        len(texto_clean) < 10,
        texto_clean.count(' ') < 2,
    ]
    
    if any(invalidos):
        return False
    
    return len(texto_clean.split()) >= 3

def construir_texto_jerarquico(hu_texto):
    criterios = extraer_criterios_jerarquicos(hu_texto)
    criterios_validos = [c for c in criterios if es_criterio_valido(c['texto'])]
    
    if not criterios_validos:
        return "No se detectaron criterios de prueba válidos", []
    
    texto = "CRITERIOS DE ACEPTACIÓN (CADA UNO DEBE TENER SU PROPIO CASO DE PRUEBA):\n\n"
    for c in criterios_validos:
        texto += f"[{c['jerarquia']}] {c['texto']}\n"
    
    return texto, criterios_validos

# =========================
# FUNCIÓN PRINCIPAL DE GENERACIÓN
# =========================
def generar_casos_prueba(hu, contexto, hu_relacionada, api_key, temperatura):
    """Función independiente para generar casos de prueba"""
    client = OpenAI(
        api_key=api_key,
        base_url="https://api.deepseek.com",
        timeout=120.0,
        max_retries=3
    )

    texto_jerarquico, criterios_validos = construir_texto_jerarquico(hu)
    
    st.session_state.criterios_validos_count = len(criterios_validos)
    
    with st.expander("🔍 Criterios detectados (cada uno requiere su caso)"):
        st.code(texto_jerarquico)
        st.info(f"📊 **{len(criterios_validos)}** criterios individuales identificados")
    
    if not criterios_validos:
        st.error("No se detectaron criterios de prueba válidos")
        return False
    
    repositorio_df = obtener_repositorio()

    columnas_contexto = [
        "ID CP",
        "Feature",
        "Escenario",
        "Estado",
        "HU",
        "CA"
    ]

    repositorio_contexto = repositorio_df[columnas_contexto].fillna("")

    # Filtrar por HU relacionada
    if hu_relacionada.strip():
        hu_lista = [
            hu.strip()
            for hu in hu_relacionada.split(",")
            if hu.strip()
        ]

        casos_relacionados = repositorio_contexto[
            repositorio_contexto["HU"]
            .astype(str)
            .apply(
                lambda x: any(
                    hu.lower() in x.lower()
                    for hu in hu_lista
                )
            )
        ]
    else:
        casos_relacionados = pd.DataFrame(
            columns=columnas_contexto
        )

    casos_historicos = casos_relacionados.to_string(index=False)

    st.success(
        f"📚 Casos relacionados encontrados: {len(casos_relacionados)}"
    )

    with st.expander("📚 Casos históricos encontrados"):
        if len(casos_relacionados) > 0:
            st.dataframe(
                casos_relacionados,
                use_container_width=True
            )
        else:
            st.warning(
                "No se encontraron casos para la HU indicada."
            )
    
    # Construir prompt usando el template
    prompt = construir_prompt(hu, texto_jerarquico, contexto, casos_historicos)

    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": "Eres un QA experto. IMPORTANTE: Cada criterio debe tener su propia fila. Usa \\n para saltos de línea en Gherkin, Precondiciones y Datos de Prueba. Responde SOLO con la tabla markdown."},
            {"role": "user", "content": prompt}
        ],
        temperature=temperatura,
        max_tokens=12000
    )

    texto_completo = response.choices[0].message.content

    # ========== PARSING MEJORADO ==========
    datos = []
    lines = texto_completo.split('\n')
    gherkin_vistos = set()
    
    for line in lines:
        line = line.strip()
        if not line or not (line.startswith('|') and line.endswith('|')):
            continue
        
        if re.match(r'^\|[\s\-:]+\|$', line):
            continue
        
        clean = re.sub(r'^\s*\|\s*|\s*\|\s*$', '', line)
        partes = [p.strip() for p in clean.split('|')]
        
        if len(partes) >= 6:
            # Procesar cada columna respetando \n
            feature = partes[0]
            escenario = partes[1]
            precondiciones = partes[2].replace('\\n', '\n').replace('<br>', '\n')
            datos_prueba = partes[3].replace('\\n', '\n').replace('<br>', '\n')
            gherkin_raw = partes[4].replace('\\n', '\n').replace('<br>', '\n')
            criterio = partes[5]
            
            # Limpiar Gherkin manteniendo saltos
            lineas_gherkin = [g_line.strip() for g_line in gherkin_raw.split('\n') if g_line.strip()]
            gherkin_final = '\n'.join(lineas_gherkin)
            
            # Verificar si el modelo agrupó múltiples criterios
            if ',' in criterio and len(criterio.split(',')) > 2:
                # Si agrupó más de 2, es sospechoso
                st.session_state.setdefault('advertencias', []).append(f"Criterio agrupado: {criterio}")
            
            # Deduplicación por Gherkin
            if gherkin_final not in gherkin_vistos:
                gherkin_vistos.add(gherkin_final)
                datos.append({
                    'Feature': feature,
                    'Escenario': escenario,
                    'Precondiciones': precondiciones,
                    'Datos de Prueba': datos_prueba,
                    'Gherkin': gherkin_final,
                    'Criterio Asociado': criterio
                })

    if datos:
        df = pd.DataFrame(datos)
        
        # Guardar en session_state para que persistan
        st.session_state["resultado_df"] = df
        st.session_state["respuesta_modelo"] = texto_completo
        
        # Limpiar advertencias viejas
        if 'advertencias' in st.session_state and not st.session_state.advertencias:
            st.session_state.advertencias = []
        
        return True
    else:
        st.error("No se detectaron casos válidos")
        with st.expander("Respuesta del modelo"):
            st.code(texto_completo)
        return False

# =========================
# CONFIGURACIÓN STREAMLIT
# =========================
st.set_page_config(page_title="Generador de Casos de Prueba", page_icon="🧪", layout="wide")

st.title("🧪 Generador Automático de Casos de Prueba")
st.markdown("**DeepSeek • QA Senior • 1 Caso por Criterio**")
st.markdown("---")

with st.sidebar:
    st.header("⚙️ Configuración")
    api_key = os.getenv("DEEPSEEK_API_KEY")
    
    if not api_key:
        api_key = st.text_input("API Key de DeepSeek:", type="password")
        if api_key:
            st.success("✅ API key ingresada")
    else:
        st.success("✅ DeepSeek API key cargada")
    
    st.markdown("---")
    st.header("📚 Contexto de la Empresa (Opcional)")
    
    contexto_default = ""
    if os.path.exists("contexto_empresa.txt"):
        with open("contexto_empresa.txt", "r", encoding="utf-8") as f:
            contexto_default = f.read()

    contexto = st.text_area(
        "Reglas de negocio, flujos, glosario:",
        value=contexto_default,
        height=120
    )
    
    temperatura = st.slider("Creatividad", 0.0, 1.0, 0.1, 0.05)

col1, col2 = st.columns([1, 1])

with col1:
    st.header("📝 Historia de Usuario")
    
    if st.button("📋 Pegar HU", use_container_width=True):
        try:
            st.session_state.hu = pyperclip.paste()
            st.rerun()
        except:
            pass

    if "hu" not in st.session_state:
        st.session_state.hu = ""

    hu = st.text_area(
        "Historia de Usuario completa:",
        value=st.session_state.hu,
        height=350,
        placeholder="Pega aquí cualquier HU con criterios jerárquicos..."
    )

    st.markdown("---")
    st.header("📋 Casos de Prueba Existentes (Opcional)")
    
    if st.button("📋 Pegar casos existentes", use_container_width=True):
        try:
            st.session_state.casos_existentes = pyperclip.paste()
            st.rerun()
        except:
            pass

    if "casos_existentes" not in st.session_state:
        st.session_state.casos_existentes = ""

    casos_existentes = st.text_area(
        "Casos de prueba ya elaborados:",
        value=st.session_state.casos_existentes,
        height=180
    )
    hu_relacionada = st.text_input(
        "HU relacionada del repositorio",
        placeholder="Ejemplo: 5784"
    )   
    
    if st.button("🚀 Analizar y Generar Casos de Prueba", type="primary", use_container_width=True):
        for key in ["resultado_df", "respuesta_modelo", "criterios_validos_count", "advertencias"]:
            st.session_state.pop(key, None)
        st.session_state["ejecutar_generacion"] = True
        st.rerun()
    
    if st.session_state.get("ejecutar_generacion", False):
        if hu.strip() and api_key:
            with st.spinner("Analizando criterios y generando casos individuales..."):
                try:
                    exito = generar_casos_prueba(hu, contexto, hu_relacionada, api_key, temperatura)
                    if exito:
                        st.session_state["generacion_counter"] = st.session_state.get("generacion_counter", 0) + 1
                        st.success("✅ Casos generados exitosamente")
                    st.session_state["ejecutar_generacion"] = False
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")
                    st.exception(e)
                    st.session_state["ejecutar_generacion"] = False
        else:
            if not hu.strip():
                st.error("❌ Por favor ingresa una Historia de Usuario")
            if not api_key:
                st.error("❌ Por favor ingresa tu API Key de DeepSeek")
            st.session_state["ejecutar_generacion"] = False

# Después de la sección de resultados, fuera del bloque if generar
with col2:
    st.header("📊 Resultados")
    
    # Mostrar dataframe si existe en session_state
    if "resultado_df" in st.session_state:
        df = st.session_state["resultado_df"]
        
        st.dataframe(
            df,
            use_container_width=True,
            height=700,
            column_config={
                "Gherkin": st.column_config.TextColumn("Gherkin", width="large"),
                "Precondiciones": st.column_config.TextColumn("Precondiciones", width="medium"),
                "Datos de Prueba": st.column_config.TextColumn("Datos de Prueba", width="medium")
            }
        )
        
        # Métricas adicionales si existen
        if "criterios_validos_count" in st.session_state:
            st.success(f"✅ **{len(df)}** casos generados")
            st.info(f"🎯 **{len(df['Criterio Asociado'].unique())}** códigos de criterio únicos")
            
            if st.session_state.criterios_validos_count != len(df):
                st.warning(f"⚠️ Se detectaron {st.session_state.criterios_validos_count} criterios pero se generaron {len(df)} casos. Algunos criterios pueden estar agrupados.")
        
        # Mostrar advertencias si hay agrupación excesiva
        if 'advertencias' in st.session_state and st.session_state.advertencias:
            with st.expander("⚠️ Posibles agrupaciones detectadas"):
                for adv in set(st.session_state.advertencias):
                    st.warning(adv)
        
        with st.expander("🔍 Ver ejemplo de Gherkin (primer caso)"):
            if len(df) > 0:
                st.code(df.iloc[0]['Gherkin'], language='gherkin')
        
        # Botones de descarga
        col_excel, col_csv = st.columns(2)
        with col_excel:
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='Casos_Prueba')
                ws = writer.sheets['Casos_Prueba']
                for idx, col in enumerate(df.columns):
                    max_len = max((df[col].astype(str).map(len).max() if not df[col].empty else 0), len(col)) + 2
                    ws.column_dimensions[chr(65 + idx)].width = min(max_len, 80)
                
                for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=5, max_col=5):
                    for cell in row:
                        if cell.value:
                            cell.alignment = cell.alignment.copy(wrapText=True)
                
                for row in ws.iter_rows():
                    ws.row_dimensions[row[0].row].height = None
            
            download_suffix = st.session_state.get("generacion_counter", 0)
            st.download_button(
                "📥 Excel", 
                output.getvalue(),
                f"casos_prueba_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                key=f"excel_download_{download_suffix}",
                use_container_width=True
            )

        with col_csv:
            df_csv = df.copy()
            df_csv['Gherkin'] = df_csv['Gherkin'].str.replace('\n', ' | ')
            df_csv['Precondiciones'] = df_csv['Precondiciones'].str.replace('\n', ' | ')
            df_csv['Datos de Prueba'] = df_csv['Datos de Prueba'].str.replace('\n', ' | ')
            st.download_button(
                "📥 CSV", 
                df_csv.to_csv(index=False),
                f"casos_prueba_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                key=f"csv_download_{download_suffix}",
                use_container_width=True
            )
        
        with st.expander("Ver respuesta completa del modelo"):
            if "respuesta_modelo" in st.session_state:
                st.code(st.session_state.respuesta_modelo)
    
    else:
        st.info("👈 Genera casos de prueba para ver los resultados aquí")