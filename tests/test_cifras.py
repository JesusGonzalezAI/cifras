"""Tests for cifras. Inputs are Spanish-language answers checked against JSON or text sources."""
import json

from cifras import sin_explicar

VENTAS = json.dumps({"rows": [{"mes": "2026-09", "total": 4120.50}, {"mes": "2026-08", "total": 4384.29},
                              {"mes": "2026-07", "total": 4999.99}]})


def test_cifras_de_la_herramienta_en_formato_castellano():
    r = ("**Septiembre 2026: 4.120,50 € en total** (30/09/2026). Para comparar: agosto fue 4.384,29 € "
         "y julio 4.999,99 €.")
    assert sin_explicar(r, [VENTAS]) == []


def test_cifra_inventada_se_detecta():
    assert sin_explicar("En septiembre el total fue 4.250,00 €.", [VENTAS]) == ["4.250,00"]


def test_inventada_aunque_la_respuesta_lleve_un_uno():
    assert sin_explicar("Con 1 llamada: el total fue 4.250 € en septiembre.", [VENTAS]) == ["4.250"]


def test_diferencia_y_porcentaje_calculados_con_cifras_de_la_respuesta():
    cuotas = json.dumps({"recibos": [{"importe": 159.5, "periodo": "2025-09"}, {"importe": 164.3}]})
    r = "La cuota pasa de 159,50 € a 164,30 € (+3,0 %, 4,80 € más)."
    # the difference in euros comes out on its own; the percentage computed "in the head" goes to review
    assert sin_explicar(r, [cuotas]) == ["3,0 %"]
    calc = '{"expr": "(164.3/159.5-1)*100", "resultado": 3.0094}'
    assert sin_explicar(r, [cuotas, calc]) == []
    r2 = "Septiembre: 4.120,50 € frente a 4.384,29 € de agosto, 263,79 € menos."
    assert sin_explicar(r2, [VENTAS]) == []


def test_fechas_anos_modelos_y_conteos_no_cuentan():
    r = ("Lo compraste el 26/12/2022 (UM580) y el Bosgame M5 el 12 de marzo de 2026; son 3 tramos, "
         "a las 07:30, con gfx1151 y 5800X3D.")
    assert sin_explicar(r, ["{}"]) == []


def test_miles_redondeos_y_porcentajes():
    datos = json.dumps({"total_unidades": 2318.0, "valor_eur": 41552.7, "tipo": 21.35})
    r = "Te quedan 2.318 unidades, unos 41.553 € brutos; el tipo efectivo fue del 21,35 %."
    assert sin_explicar(r, [datos]) == []


def test_cifra_de_la_pregunta_o_del_contexto_vale():
    assert sin_explicar("Con 10.000 € en placas tardarías en amortizarlas…", ["¿compensan placas por 10.000 €?"]) == []


def test_sin_cifras_ni_fuentes_no_rompe():
    assert sin_explicar("", []) == []
    assert sin_explicar("Hola, ¿qué tal?", []) == []


def test_total_de_una_columna_de_la_respuesta_se_explica():
    r = ("| Fecha | Unidades | Valor |\n|---|---:|---:|\n| 01/09 | 30 | 120,10 € |\n| 04/09 | 50 | 200,40 € |\n"
         "| 05/09 | 72 | 288,70 € |\n| 07/09 | 40 | 160,20 € |\n| **Total** | **192** | **769,40 €** |")
    fuente = ["lotes: 30 uds 120.10; 50 uds 200.40; 72 uds 288.70; 40 uds 160.20"]
    assert sin_explicar(r, fuente) == []
    assert sin_explicar(r.replace("192", "195"), fuente) == ["195"]


def test_porcentaje_de_cabeza_va_al_repaso():
    # "11,3 %" used to pass as 12,25 - 0,94; the real increase is +7,7 %.
    fuente = ['[{"importe": -13.19}, {"importe": -12.25}]']
    mal = "Era 12,25 € y ahora 13,19 €: ~0,94 € más al mes (≈11,3 % de subida)."
    assert sin_explicar(mal, fuente) == ["11,3 %"]
    # correctly computed but "in the head": also goes to review; with `calc` in the sources it passes
    bien = "Era 12,25 € y ahora 13,19 €: 0,94 € más al mes (+7,7 %)."
    assert sin_explicar(bien, fuente) == ["7,7 %"]
    assert sin_explicar(bien, fuente + ['{"resultado": 7.673}']) == []


def test_porcentaje_con_el_numerador_equivocado_no_pasa():
    # 12.400 / 210.000 = 5,9 % is a valid division, but the position is 12.400 + 8.600 = 21.000 (10 %).
    fuente = ['{"acciones_a_eur": 12400, "acciones_b_eur": 8600, "total_fondos": 210000}']
    r = "Tienes 12.400 € en acciones de ACME de 210.000 € en fondos: ACME es el 5,9 % de tus fondos."
    assert sin_explicar(r, fuente) == ["5,9 %"]


def test_unidad_pegada_en_la_fuente_se_lee():
    fuente = ["100%|██| 12/12 [00:30<00:00, 2.5s/it]", "Mem: 46Gi 8.4Gi 37Gi", "Prime 240W USB-C cable"]
    r = "El lote tardó 2,5 s; usas 8,4 GiB de 46; compra el cable de 240 W."
    assert sin_explicar(r, fuente) == []
    # a similar number that is not there is still a doubt
    assert sin_explicar("El lote tardó 2,7 s y el cable es de 250 W.", fuente) == ["2,7", "250"]


def test_fuente_con_texto_escapado_urls_y_codigo():
    # a page dumped as escaped text ("\n617,14 €"), a URL glued to JSON, a number between backticks
    fuente = ['{"texto": "Precio\\n617,14 €\\nEntrega"}',
              '{"logo_url":"https://img.x/GOOGL.png","vol_1y":42.77,"per":16.1}',
              "el informe dice `variacion: 1.11` y el otro +1,61"]
    r = "El Transcend sale a 617,14 €; volatilidad del 42,8 % y una variación del 1,11 %."
    assert sin_explicar(r, fuente) == []
    assert sin_explicar("Sale a 627,14 € con volatilidad del 44,8 %.", fuente) == ["627,14", "44,8 %"]


def test_conversion_exacta_de_unidad():
    fuente = ["Intel Graphics 4 Xe3 with a clock rate of up to 2450 MHz",
              "**Größe & Gewicht**:\\n\\n9,96 x 3,25 x 7,49 cm, 234g",
              '{"volume":"vol2","available_bytes":2303910346752,"use_percent":70.0}']
    r = "iGPU a 2,45 GHz; mide 99,6×32,5×74,9 mm; te quedan 2,30 TB libres."
    assert sin_explicar(r, fuente) == []
    # a figure in a unit that does not correspond is still a doubt (2,10 are TiB, not TB)
    assert sin_explicar("iGPU a 2,6 GHz; mide 99,6×35×74,9 mm; quedan 2,10 TB.", fuente) == ["2,6", "35", "2,10"]


def test_lista_de_calc_sin_espacios():
    # a `calc` list written without spaces ("[1300,200]") must not be read as one number
    fuente = ['{"expr":"[800+500, 800+500-1100]","resultado":[1300,200]}',
              '{"resultado":[740.8100000000013,2.4725036755090213,2.439998466543826]}']
    r = "La cuenta sube a ~1.300 €, con 200 € de margen; +2,47 % y +2,44 %, unos 741 €."
    assert sin_explicar(r, fuente) == []
    assert sin_explicar("Con 207 € de margen y +2,74 %.", fuente) == ["207", "2,74 %"]


def test_porcentaje_de_la_herramienta_y_suma_de_porcentajes():
    # a percentage that the tool returns is valid as is, and a column of percentages adds up
    pesos = "World 120.000 € de 200.000 € (60,0 %), Tech 25,0 % y Bonds 15,0 %: total 100 %."
    assert sin_explicar(pesos, ['{"v": [120000, 200000, 60.0, 25.0, 15.0, 100]}']) == []
    # a weight computed "in the head" (60,0 = 120.000 / 200.000) is no longer accepted on its own
    assert sin_explicar(pesos, ['{"v": [120000, 200000, 25.0, 15.0, 100]}']) == ["60,0 %"]


def test_importe_en_rango_de_anios_se_coteja():
    assert sin_explicar("El total fue 2010 €.", ['{"total": 9999}']) == ["2010"]
    assert sin_explicar("La factura fue de 2027 €.", ["{}"]) == ["2027"]
    assert sin_explicar("El total fue 2010 €.", ['{"total": 2010}']) == []


def test_anio_no_es_operando():
    assert sin_explicar("En 2026 recibí 3 facturas: 6.078 €.", ['{"nada": 1}']) == ["6.078"]


def test_anio_sigue_ignorado():
    assert sin_explicar("En 2026 el total fue 5.008,32 €.", ['{"total": 5008.32}']) == []
    assert sin_explicar("De 2024 a 2025 subió.", ["{}"]) == []
