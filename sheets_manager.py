import gspread
import pandas as pd
from google.oauth2.service_account import Credentials

# ==========================
# CONFIGURACIÓN
# ==========================

SPREADSHEET_ID = "1Bz_5z9Fm9eTJFbzhOrJOovjNFuhpfo14h8rNNl4pk4c"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# ==========================
# AUTENTICACIÓN
# ==========================

CREDS = Credentials.from_service_account_file(
    "credenciales.json",
    scopes=SCOPES
)

cliente = gspread.authorize(CREDS)

# ==========================
# FUNCIONES
# ==========================

def obtener_repositorio():
    """
    Lee toda la hoja 'Repositorio (BDD)'
    y devuelve un DataFrame.
    """

    sheet = cliente.open_by_key(SPREADSHEET_ID)

    hoja = sheet.worksheet("Repositorio (BDD)")

    registros = hoja.get_all_records()

    df = pd.DataFrame(registros)

    return df


def obtener_cambios():
    """
    Lee la hoja 'Cambios'
    """

    sheet = cliente.open_by_key(SPREADSHEET_ID)

    hoja = sheet.worksheet("Cambios")

    registros = hoja.get_all_records()

    df = pd.DataFrame(registros)

    return df


# ==========================
# PRUEBA
# ==========================

if __name__ == "__main__":

    repositorio_df = obtener_repositorio()

    print("\n=== INFORMACIÓN DEL REPOSITORIO ===\n")

    print(f"Total registros: {len(repositorio_df)}")

    print("\nColumnas encontradas:\n")

    for col in repositorio_df.columns:
        print(f"- {col}")

    print("\nPrimeros 5 registros:\n")

    print(repositorio_df.head())