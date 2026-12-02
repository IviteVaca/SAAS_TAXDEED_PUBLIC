# TaxDeed Scraper

Busca subastas de Tax Deed en los portales RealAuction (AZ, CO, FL) y muestra
los resultados en una interfaz, con descarga opcional a Excel.

## Uso

    python main.py

1. Arriba a la derecha: usuario y contrasena de RealAuction (o las variables de entorno RA_USER / RA_PASS).
2. Elegis estados y condados (hay buscador), fechas Desde / Hasta y cuantos navegadores
   (la app recomienda segun la RAM libre).
3. INICIAR BUSQUEDA -> corre en segundo plano; Pausar / Parar sin perder lo encontrado.
4. Pestana **Propiedades**: vistas rapidas (mejores oportunidades, mayor margen,
   Assessed > oferta, mas caras/baratas, proximos 7 dias, favoritas), filtros por
   estado, condado, oferta min/max, Assessed min, Valor/Oferta min y fechas; ficha
   completa, abrir en el sitio, ver en mapa, favoritas, exportar la vista a Excel.
5. Pestana **Resumen**: indicadores, tabla por condado, top 15 oportunidades y agenda
   de subastas (doble clic lleva a las propiedades).
6. Pestana **Calendario**: un mes con todas las subastas de todos los condados; cada dia
   muestra condado, hora y cantidad de propiedades. Clic en un dia = detalle; doble clic
   = sus propiedades.
7. **Base de datos** (`taxdeed.db`): todo lo encontrado queda guardado y aparece al abrir.
   Con "Solo bajar propiedades nuevas" una busqueda repetida no vuelve a bajar lo que ya
   esta; solo agrega lo nuevo y actualiza el estado de lo que se cerro.
8. **Revisar actualizaciones**: elegis subastas guardadas (condado + fecha) y solo se abren
   esos dias. Marca cada propiedad como Activa, Redimida (el dueno pago), Vendida (con monto
   y comprador), Cancelada o Ya no aparece, y guarda el historial de cambios.
9. **Inundacion (FEMA)**: "Analizar lo que se ve" ubica cada direccion y consulta la zona
   de FEMA (gratis). Floodway = descartada; riesgo alto/moderado = sirve solo si la oferta
   esta al menos X% (30 por defecto) bajo el Assessed; riesgo bajo = sirve.
10. **Mapa**: "Ver en el mapa" abre en el navegador todas las propiedades filtradas
    (Leaflet). Color = riesgo FEMA, icono = casa / lote vacio (necesita Regrid) / sin datos,
    fondo a eleccion (calles, satelital o claro) y capa oficial de zonas de inundacion de
    FEMA. Cada punto abre su ficha con foto aerea del lote, oferta, Assessed, decision y
    enlaces. El mapa queda guardado en `mapa_taxdeed.html`: "Abrir mapa guardado" lo abre
    sin volver a ubicar nada.
11. **Ya revisadas**: boton "Ya la revise" (o clic derecho) marca lo seleccionado en la base;
    sale en gris con un check y las vistas "Esconder las que ya revise" / "Solo las que ya
    revise" las filtran. Dentro del mapa tambien se puede marcar desde el globo y esconderlas.
12. **Crear ficha**: marca una o varias propiedades (Ctrl / Shift) y "Crear ficha" arma un
    HTML limpio para mostrarle a un cliente: foto, ID, precio de inicio y assessed value.
    Nada interno (ni FEMA, ni decisiones, ni margenes). Se imprime o se guarda como PDF con
    Ctrl+P y queda en la carpeta `fichas/`. Las fotos van incrustadas: el archivo se puede
    enviar y se ve sin internet.
    Fotos: la aerea de Esri es gratis y no necesita nada. Para la foto de la fachada desde la
    calle, pone una llave de Google Street View en `streetview_key.txt` (o la variable
    GOOGLE_STREETVIEW_KEY); opcionalmente un token de Mapillary en `mapillary_token.txt`.
13. "Guardar todo en Excel" agrega una hoja nueva a taxdeed_busquedas.xlsx;
   "Abrir busqueda guardada" la vuelve a cargar para analizarla sin scrapear.

Valor/Oferta = Assessed Value / Opening Bid. Assessed es el valor fiscal del condado,
no el de mercado.

## Estructura

    main.py                 punto de entrada
    mapa_condados.csv       mapa condado -> dominio (NO borrar: lo usa la app)
    taxdeed/
      config.py             credenciales de prueba, limites, columnas
      utils.py              log, parseo de fichas
      sitios.py             carga el mapa de condados
      recursos.py           navegadores recomendados segun RAM / CPU
      analisis.py           montos, Valor/Oferta, margen, vistas, resumenes
      favoritas.py          favoritas guardadas en favoritas.json
      db.py                 base de datos SQLite (propiedades, historial, barridos)
      fema.py               riesgo de inundacion + coordenadas (Census/Esri + FEMA NFHL)
      mapa.py               arma el mapa Leaflet y lo abre en el navegador
      fotos.py              fotos de la propiedad (Street View / Mapillary / aerea Esri)
      ficha.py              ficha tecnica en HTML para mostrarle a un cliente
      regrid.py             cliente de la API de Regrid con cache (necesita token)
      storage.py            guardar / exportar / abrir busquedas en Excel
      control.py            pausar / reanudar / parar
      worker.py             un navegador (login, calendario, paginas, detalle)
      scraper.py            reparte los condados entre N navegadores en paralelo
      descubrir.py          regenera mapa_condados.csv
      gui/
        styles.py           paleta azul / blanco
        app.py              ventana: cuenta, seleccion, monitor, pestanas
        propiedades.py      pestana Propiedades
        resumen.py          pestana Resumen
        calendario.py       pestana Calendario (todas las subastas por dia)
        actualizaciones.py  ventana para elegir que subastas revisar

## Regenerar el mapa de condados

Si agregan condados nuevos al sistema:

    python -m taxdeed.descubrir

Solo resuelve los que faltan (usa el CSV como cache).

## Dependencias

    pip install undetected-chromedriver selenium beautifulsoup4 lxml requests tkcalendar openpyxl psutil
