# Sesión 8 - Equipo 7

**Fecha:** 30-09-2026  
**Curso:** Web Semántica.  
**Asunto:** Modelo RDF, diseño OWL y consultas SPARQL, ajustados a los datos reales del sistema  
**Asistentes:**

- Alejandro Amador Ruiz
- José Miguel Calderón Castaño
- Brahian Estiven Rendon Murillo

---

## 0. Nota sobre esta versión

El borrador de la sesión traía el modelo poblado con un ejemplo inventado (Palm Beach,
parcela `00-42-45-05-01-000-0070`) y atribuía a Regrid datos que en realidad no entrega.
Esta versión reemplaza esos ejemplos por **datos reales extraídos del sistema** y corrige
tres cosas que, como estaban, hacían el modelo inconsistente con la fuente:

| # | Qué decía el borrador | Qué pasa en realidad | Efecto |
|---|---|---|---|
| 1 | `td:pujaInicial`, caso y certificado cuelgan de `td:Subasta` | La puja es **por lote**, no por jornada: la jornada de Duval del 14-10-2026 tiene **157 lotes con 148 pujas distintas** | Se agrega la clase `td:LoteDeSubasta`; `td:Subasta` pasa a ser la jornada (condado + fecha + hora) |
| 2 | Los datos FEMA tienen `fuenteOrigen "Regrid"` y traen `categoriaRiesgoNRI` e `indiceRiesgoHuracan` | Los datos FEMA salen del servicio público **FEMA NFHL** (capa 28), que entrega `FLD_ZONE`, `ZONE_SUBTY`, `SFHA_TF` y `STATIC_BFE`. No se consulta NRI ni índice de huracán | La categoría de riesgo pasa a ser **derivada** por nuestra regla, no un dato de la fuente. `RiesgoHuracan` queda declarada sin poblar |
| 3 | `valorCatastralTotal` y `valorTerreno` con `fuenteOrigen "Regrid"` | El valor catastral viene del **portal del condado** (`Assessed Value`). Regrid **no cubre Florida** con nuestra suscripción: responde literalmente `"This area is not included in API trials."` | `valorCatastralTotal` cambia de fuente; `valorTerreno` y todo lo de `Propietario` quedan sin poblar |

Además se incorpora al modelo algo que el sistema ya produce y el borrador no contemplaba:
el **seguimiento del estado del lote** (activo, redimido, vendido, cancelado), que es la
evidencia de que el dueño pagó y la propiedad salió de subasta.

---

## 9.0 Fuentes de datos reales (base del poblamiento)

Todo lo que sigue está medido sobre la base del sistema al 30-09-2026.

| Fuente | Qué entrega | Cobertura real hoy | `fuenteOrigen` |
|---|---|---|---|
| **RealAuction** (`*.realtaxdeed.com`) | Lote, caso, certificado, puja inicial, parcel ID, dirección, descripción legal, valor catastral, fecha y hora | **2.143 lotes**, 31 condados de Florida, 106 jornadas, del 17-09-2026 al 02-06-2027 | `"RealTaxDeed"` |
| **FEMA NFHL**, capa 28 (público, sin llave) | `FLD_ZONE`, `ZONE_SUBTY`, `SFHA_TF`, `STATIC_BFE` | **492 direcciones** consultadas | `"FEMA NFHL"` |
| **US Census Geocoder** (público) | Coordenadas de la dirección | 406 exactas (381 Census + 25 Esri) | `"US Census Geocoder"` |
| **Esri World Geocoder** (respaldo) | Coordenadas cuando Census falla | 81 aproximadas (a nivel de calle) | `"Esri World Geocoder"` |
| **Regrid** (API v2, suscripción de prueba) | Uso del suelo, zonificación, acres, año, valores, dueño | **0 parcelas de Florida.** Verificado: `403 — "This area is not included in API trials."` | `"Regrid"` |
| **Derivados del sistema** | Nivel de riesgo, margen de descuento, recomendación, estado de seguimiento | Sobre lo que hay dato | `"Inferencia"` |

**Completitud de los campos clave** (sobre 2.143 lotes):

- Parcel ID: 2.085 (97,3 %)
- Valor catastral (`Assessed Value`): 1.459 (68,1 %) — hay condados, como Lee, que no lo publican
- Zona FEMA analizada: 492 (23,0 %) — el análisis es a demanda, sobre lo que el usuario filtra
- Con los tres datos a la vez (puja + catastral + FEMA): **346 lotes**, que son los únicos sobre los que hoy se puede emitir recomendación completa

**Distribución real del riesgo FEMA** (492 analizadas): Bajo 360 · Alto 95 · Moderado 32 · Sin datos 5.
Zonas encontradas: `X` 392 · `AE` 79 · `AH` 8 · `A` 7 · `VE` 1 · sin zona 5.

---

## 9. Modelo RDF

Se mantiene el patrón de URI `http://taxdeed.equipo7.edu.co/recurso/{tipo}-{condado}-{identificador}`
y el espacio de nombres propio (`td:`) junto a `rdf`, `rdfs`, `xsd` y `geo` (WGS84).

### 9.1 Estructura de tres niveles

La corrección central: entre la jornada y la propiedad hay un **lote de subasta**, que es la
unidad real que publica el portal (identificada por su `AID`). De ahí cuelgan la puja, el caso,
el certificado y el estado.

```
Condado ──< Subasta (jornada: fecha + hora) ──< LoteDeSubasta (AID, puja, caso, certificado, estado)
                                                      │
                                                      └── Propiedad (parcel ID, dirección, descripción legal)
                                                              ├── FEMA ── RiesgoInundacion
                                                              ├── ValoracionEconomica
                                                              └── Ubicacion
```

### 9.2 Poblamiento real (RF-09)

Lote `1512365` del condado de Lee, jornada del 22-09-2026. **Todos los valores son los que
el sistema tiene guardados**, incluida la zona FEMA y el descuento calculado.

```turtle
@prefix td:  <http://taxdeed.equipo7.edu.co/onto#> .
@prefix res: <http://taxdeed.equipo7.edu.co/recurso/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix rdfs:<http://www.w3.org/2000/01/rdf-schema#> .
@prefix geo: <http://www.w3.org/2003/01/geo/wgs84_pos#> .

res:condado-lee a td:Condado ;
    rdfs:label "Lee" ;
    td:portalSubastas "https://lee.realtaxdeed.com" .

res:subasta-lee-20260922 a td:Subasta ;
    td:perteneceACondado res:condado-lee ;
    td:fechaSubasta "2026-09-22"^^xsd:date ;
    td:horaSubasta "10:00:00"^^xsd:time ;
    td:zonaHoraria "ET" ;
    td:fuenteOrigen "RealTaxDeed" ;
    td:fechaCaptura "2026-09-17"^^xsd:date .

res:lote-lee-1512365 a td:LoteDeSubasta ;
    td:identificadorPortal "1512365" ;
    td:ofertadoEn res:subasta-lee-20260922 ;
    td:identificadaPorCaso res:caso-2026000304 ;
    td:identificadaPorCertificado res:certificado-24-00174 ;
    td:tipoCaso "TAXDEED" ;
    td:pujaInicial "4560.01"^^xsd:decimal ;
    td:estadoSeguimiento "Subasta pasada" ;
    td:urlFicha "https://lee.realtaxdeed.com/index.cfm?zaction=auction&zmethod=details&AID=1512365" ;
    td:fuenteOrigen "RealTaxDeed" ;
    td:fechaCaptura "2026-09-17"^^xsd:date .

res:caso-2026000304        a td:Caso        ; rdfs:label "2026000304" .
res:certificado-24-00174   a td:Certificado ; rdfs:label "24-00174" .

res:propiedad-lee-134322C3054540140 a td:Propiedad ;
    td:tieneParcelID "13-43-22-C3-05454.0140" ;
    td:direccion "4116 NW 38TH LN CAPE CORAL, FL 33993" ;
    td:descripcionLegal "LOTS 14 AND 15, BLOCK 5454, CAPE CORAL SUBDIVISION, UNIT 90..." ;
    td:seSubastaEn res:lote-lee-1512365 ;
    td:tieneUbicacion res:ubicacion-134322C3054540140 ;
    td:tieneDatosFEMA res:fema-134322C3054540140 ;
    td:presentaRiesgo res:riesgo-inund-134322C3054540140 ;
    td:tieneValoracion res:valoracion-134322C3054540140 ;
    td:estadoEnlace "no_resuelto" ;          # Regrid no cubre Florida — ver 12.1
    td:fuenteOrigen "RealTaxDeed" ;
    td:fechaCaptura "2026-09-17"^^xsd:date .

res:ubicacion-134322C3054540140 a td:Ubicacion ;
    geo:lat  "26.727016614865"^^xsd:decimal ;
    geo:long "-82.056803823495"^^xsd:decimal ;
    td:precisionUbicacion "exacta" ;
    td:fuenteOrigen "US Census Geocoder" ;
    td:fechaCaptura "2026-09-20"^^xsd:date .

res:fema-134322C3054540140 a td:FEMA ;
    td:zonaInundacionFEMA "AE" ;
    td:subtipoZona "COASTAL FLOODPLAIN" ;
    td:esZonaEspecial "true"^^xsd:boolean ;              # SFHA_TF = "T"
    td:elevacionBaseInundacion "8.0"^^xsd:decimal ;      # STATIC_BFE, en pies
    td:fuenteOrigen "FEMA NFHL" ;
    td:fechaCaptura "2026-09-20"^^xsd:date .

res:riesgo-inund-134322C3054540140 a td:RiesgoInundacion ;
    td:derivadoDe res:fema-134322C3054540140 ;
    td:categoriaRiesgo "Alto" ;                          # derivado: zona AE ∈ zonas especiales
    td:fuenteOrigen "Inferencia" ;
    td:fechaCaptura "2026-09-20"^^xsd:date .

res:valoracion-134322C3054540140 a td:ValoracionEconomica ;
    td:valorCatastralTotal "40375.00"^^xsd:decimal ;
    td:fuenteOrigen "RealTaxDeed" ;                      # no Regrid: lo publica el condado
    td:fechaCaptura "2026-09-17"^^xsd:date .

res:recomendacion-134322C3054540140 a td:RecomendacionFavorable ;
    td:aplicaA res:propiedad-lee-134322C3054540140 ;
    td:margenDescuento "88.71"^^xsd:decimal ;
    td:sustentadaEn res:criterio-riesgo-lee-1512365, res:criterio-precio-lee-1512365 ;
    td:fuenteOrigen "Inferencia" ;
    td:fechaCaptura "2026-09-20"^^xsd:date .

res:criterio-riesgo-lee-1512365 a td:Criterio ;
    rdfs:comment "Riesgo alto de inundacion: zona AE, llanura costera, BFE 8 pies." .
res:criterio-precio-lee-1512365 a td:Criterio ;
    rdfs:comment "Puja inicial (4.560,01) un 88,7% por debajo del valor catastral (40.375,00); el minimo exigido en riesgo alto es 30%." .
```

Nótese que la recomendación es **Favorable pese al riesgo alto**: así funciona la regla real
del sistema (9.4), donde un descuento suficiente compensa la zona inundable.

### 9.3 Seguimiento del estado (lo que el borrador no modelaba)

El portal deja de mostrar un lote cuando el dueño paga. El sistema lo detecta comparando lo
guardado contra lo que el sitio muestra hoy, y anota el cambio. Estado actual de los 2.143 lotes:
**Activa 2.045 · Redimida 30 · Vendida 19 · Cancelada 2 · Subasta pasada 47**, con 51 cambios
registrados.

```turtle
res:lote-clay-1509681 a td:LoteDeSubasta ;
    td:identificadorPortal "1509681" ;
    td:pujaInicial "1741.86"^^xsd:decimal ;
    td:estadoSeguimiento "Redimida" ;
    td:detalleEstado "Redeemed" ;
    td:fuenteOrigen "RealTaxDeed" .

res:observacion-clay-1509681-01 a td:ObservacionEstado ;
    td:observaA res:lote-clay-1509681 ;
    td:estadoAnterior "Activa" ;
    td:estadoNuevo "Redimida" ;
    td:fechaObservacion "2026-09-17T22:45:47"^^xsd:dateTime ;
    td:fuenteOrigen "RealTaxDeed" .
```

### 9.4 Reglas de derivación (las que ejecuta el sistema)

**De zona FEMA a categoría de riesgo:**

| Condición sobre la zona | Categoría |
|---|---|
| `ZONE_SUBTY` contiene `FLOODWAY`, o zona `OPEN WATER` | Imposible construir |
| Zona ∈ {A, AE, AH, AO, AR, A99, V, VE} | Alto |
| Zona `X` con subtipo `0.2 PCT ANNUAL CHANCE` o `LEVEE` | Moderado |
| Zona `X` (resto) | Bajo |
| Sin zona, o dirección no ubicada | Sin datos |

**De categoría y precio a recomendación** (descuento = (catastral − puja) / catastral):

| Situación | Clase de recomendación |
|---|---|
| Imposible construir | `RecomendacionDesaconsejada` |
| Riesgo bajo | `RecomendacionFavorable` |
| Riesgo alto o moderado **y** descuento ≥ 30 % | `RecomendacionFavorable` |
| Riesgo alto o moderado **y** descuento < 30 % | `RecomendacionDesaconsejada` |
| Riesgo alto o moderado **y** sin valor catastral | `RecomendacionInsuficiente` |
| Sin zona FEMA | sin recomendación (no se emite) |

El umbral del 30 % es un parámetro, no una constante del modelo: el usuario lo cambia en la
herramienta. Sobre los 346 lotes con datos completos hoy: **342 favorables, 3 insuficientes,
1 desaconsejada**.

### 9.5 Trazabilidad (RF-10, RNF-03)

Todo individuo poblado lleva `td:fuenteOrigen` y `td:fechaCaptura`, con estos valores posibles:
`"RealTaxDeed"`, `"FEMA NFHL"`, `"US Census Geocoder"`, `"Esri World Geocoder"`, `"Regrid"`,
`"Inferencia"`. Eso permite reconstruir de dónde y de cuándo salió cada dato, y separar lo
observado de lo inferido.

El estado del enlace entre fuentes (RF-06) se desdobla, porque son dos cosas distintas:

- `td:precisionUbicacion` sobre `td:Ubicacion` — `{exacta, aproximada, no_ubicada}`: cuán
  confiable es el punto con que se consultó FEMA (406 exactas, 81 aproximadas, 5 no ubicadas).
- `td:estadoEnlace` sobre `td:Propiedad` — `{resuelto, no_resuelto, sin_acceso}`: si se logró
  cruzar con la fuente externa de parcelas. Hoy **ninguna propiedad de Florida está resuelta**.

---

## 10. Diseño OWL

Sintaxis Manchester, como quedará declarada en el archivo OWL. Se marca con `⊘` lo que se
declara pero **no se puebla** con las fuentes actuales (ver sección 12).

### 10.1 Clases y jerarquía

```
Class: Condado
Class: Subasta                  # jornada: condado + fecha + hora
Class: LoteDeSubasta            # NUEVO: la unidad que publica el portal (AID)
Class: Propiedad
Class: Caso
Class: Certificado
Class: Ubicacion                # NUEVO: coordenadas y su precision
Class: ObservacionEstado        # NUEVO: cambio de estado detectado en el portal
Class: Propietario                                            ⊘
Class: FEMA
Class: FactorDeRiesgo
Class: RiesgoInundacion   SubClassOf: FactorDeRiesgo
Class: RiesgoHuracan      SubClassOf: FactorDeRiesgo          ⊘
Class: ValoracionEconomica
Class: Criterio
Class: Recomendacion
Class: RecomendacionFavorable     SubClassOf: Recomendacion
Class: RecomendacionConReservas   SubClassOf: Recomendacion
Class: RecomendacionDesaconsejada SubClassOf: Recomendacion
Class: RecomendacionInsuficiente  SubClassOf: Recomendacion

DisjointClasses: RecomendacionFavorable, RecomendacionConReservas,
                 RecomendacionDesaconsejada, RecomendacionInsuficiente
DisjointClasses: RiesgoInundacion, RiesgoHuracan
```

### 10.2 Propiedades de objeto

```
ObjectProperty: perteneceACondado
    Domain: Subasta          Range: Condado              Characteristics: Functional
ObjectProperty: ofertadoEn                 # NUEVO
    Domain: LoteDeSubasta    Range: Subasta              Characteristics: Functional
ObjectProperty: seSubastaEn                # cambia de rango: ahora apunta al lote
    Domain: Propiedad        Range: LoteDeSubasta        Characteristics: Functional
ObjectProperty: identificadaPorCaso        # cambia de dominio: Subasta -> LoteDeSubasta
    Domain: LoteDeSubasta    Range: Caso                 Characteristics: Functional
ObjectProperty: identificadaPorCertificado # cambia de dominio
    Domain: LoteDeSubasta    Range: Certificado
ObjectProperty: tieneUbicacion             # NUEVO
    Domain: Propiedad        Range: Ubicacion            Characteristics: Functional
ObjectProperty: tieneDatosFEMA
    Domain: Propiedad        Range: FEMA                 Characteristics: Functional
ObjectProperty: presentaRiesgo
    Domain: Propiedad        Range: FactorDeRiesgo
ObjectProperty: tieneValoracion
    Domain: Propiedad        Range: ValoracionEconomica  Characteristics: Functional
ObjectProperty: derivadoDe
    Domain: FactorDeRiesgo   Range: FEMA
ObjectProperty: observaA                   # NUEVO
    Domain: ObservacionEstado Range: LoteDeSubasta       Characteristics: Functional
ObjectProperty: aplicaA
    Domain: Recomendacion    Range: Propiedad            Characteristics: Functional
ObjectProperty: sustentadaEn
    Domain: Recomendacion    Range: Criterio
ObjectProperty: tienePropietario
    Domain: Propiedad        Range: Propietario                              ⊘
```

### 10.3 Propiedades de datos

```
# --- Propiedad
DataProperty: tieneParcelID       Domain: Propiedad  Range: xsd:string   Characteristics: Functional
DataProperty: direccion           Domain: Propiedad  Range: xsd:string
DataProperty: descripcionLegal    Domain: Propiedad  Range: xsd:string
DataProperty: estadoEnlace        Domain: Propiedad  Range: xsd:string
                                  # {resuelto, no_resuelto, sin_acceso} — RF-06
# --- Subasta y lote
DataProperty: fechaSubasta        Domain: Subasta        Range: xsd:date
DataProperty: horaSubasta         Domain: Subasta        Range: xsd:time
DataProperty: pujaInicial         Domain: LoteDeSubasta  Range: xsd:decimal   # antes en Subasta
DataProperty: identificadorPortal Domain: LoteDeSubasta  Range: xsd:string  Characteristics: Functional
DataProperty: tipoCaso            Domain: LoteDeSubasta  Range: xsd:string
DataProperty: urlFicha            Domain: LoteDeSubasta  Range: xsd:anyURI
DataProperty: estadoSeguimiento   Domain: LoteDeSubasta  Range: xsd:string
                 # {Activa, Redimida, Vendida, Cancelada, Ya no aparece, Subasta pasada}
DataProperty: detalleEstado       Domain: LoteDeSubasta  Range: xsd:string
# --- Observacion
DataProperty: estadoAnterior      Domain: ObservacionEstado Range: xsd:string
DataProperty: estadoNuevo         Domain: ObservacionEstado Range: xsd:string
DataProperty: fechaObservacion    Domain: ObservacionEstado Range: xsd:dateTime
# --- Ubicacion
DataProperty: precisionUbicacion  Domain: Ubicacion  Range: xsd:string  # {exacta, aproximada, no_ubicada}
# --- FEMA (atributos de la capa NFHL 28)
DataProperty: zonaInundacionFEMA      Domain: FEMA  Range: xsd:string    # FLD_ZONE
DataProperty: subtipoZona             Domain: FEMA  Range: xsd:string    # ZONE_SUBTY
DataProperty: esZonaEspecial          Domain: FEMA  Range: xsd:boolean   # SFHA_TF
DataProperty: elevacionBaseInundacion Domain: FEMA  Range: xsd:decimal   # STATIC_BFE, en pies
DataProperty: categoriaRiesgoNRI      Domain: FEMA  Range: xsd:string                    ⊘
DataProperty: indiceRiesgoHuracan     Domain: FEMA  Range: xsd:string                    ⊘
DataProperty: elevacionTerreno        Domain: FEMA  Range: xsd:decimal                   ⊘
# --- Riesgo (derivado)
DataProperty: categoriaRiesgo  Domain: FactorDeRiesgo  Range: xsd:string
                 # {Bajo, Moderado, Alto, Imposible construir, Sin datos}
# --- Valoracion
DataProperty: valorCatastralTotal  Domain: ValoracionEconomica  Range: xsd:decimal
DataProperty: valorTerreno         Domain: ValoracionEconomica  Range: xsd:decimal       ⊘
# --- Recomendacion
DataProperty: margenDescuento  Domain: Recomendacion  Range: xsd:decimal   # % bajo el catastral
# --- Trazabilidad (toda clase poblada)
DataProperty: fuenteOrigen  Range: xsd:string
      # {RealTaxDeed, FEMA NFHL, US Census Geocoder, Esri World Geocoder, Regrid, Inferencia}
DataProperty: fechaCaptura  Range: xsd:date
```

### 10.4 Restricciones (axiomas de clase)

```
Class: Propiedad
    SubClassOf: seSubastaEn exactly 1 LoteDeSubasta,
                tieneParcelID max 1 xsd:string
Class: LoteDeSubasta
    SubClassOf: ofertadoEn exactly 1 Subasta,
                pujaInicial exactly 1 xsd:decimal,
                estadoSeguimiento exactly 1 xsd:string
Class: Subasta
    SubClassOf: perteneceACondado exactly 1 Condado,
                fechaSubasta exactly 1 xsd:date
Class: FactorDeRiesgo
    SubClassOf: derivadoDe min 1 FEMA
Class: Recomendacion
    SubClassOf: aplicaA exactly 1 Propiedad,
                sustentadaEn min 1 Criterio
Class: ObservacionEstado
    SubClassOf: observaA exactly 1 LoteDeSubasta,
                fechaObservacion exactly 1 xsd:dateTime
```

**Dos cardinalidades que se relajaron a propósito, por el dato real:**

- `Propiedad` **no** exige `tieneValoracion`: el 31,9 % de los lotes no trae valor catastral
  (condados como Lee no lo publican). Exigirlo volvería inconsistente un tercio del grafo.
- `Propiedad` **no** exige `tieneDatosFEMA`: el análisis FEMA es a demanda (492 de 2.143).

Sí se mantiene `seSubastaEn exactly 1`, que con la nueva estructura por fin es cierto: cada
propiedad publicada corresponde a un lote y cada lote a una jornada. Estos axiomas son los
que un razonador (HermiT o Pellet) usará para validar la consistencia del grafo poblado.

---

## 11. Consultas SPARQL

Ajustadas al modelo de 9.1–9.4. Cada una indica el **resultado real esperado** sobre el grafo
poblado hoy, que sirve de prueba de la consulta.

**1. Lotes de una jornada con puja muy por debajo del valor catastral** (la corrección del
nivel estructural: la puja se lee del lote, no de la jornada)

```sparql
PREFIX td: <http://taxdeed.equipo7.edu.co/onto#>
PREFIX xsd:<http://www.w3.org/2001/XMLSchema#>
SELECT ?propiedad ?parcelID ?pujaInicial ?valorCatastral
WHERE {
  ?propiedad td:seSubastaEn   ?lote ;
             td:tieneValoracion ?valoracion ;
             td:tieneParcelID  ?parcelID .
  ?lote      td:ofertadoEn    ?subasta ;
             td:pujaInicial   ?pujaInicial .
  ?subasta   td:fechaSubasta  "2026-10-14"^^xsd:date .
  ?valoracion td:valorCatastralTotal ?valorCatastral .
  FILTER (?pujaInicial < 0.5 * ?valorCatastral)
}
ORDER BY ?pujaInicial
```

> Esperado: **145 lotes** de los 268 con valor catastral de esa jornada (310 en total),
> repartidos en Duval 136, Hernando 7 y Marion 2. Palm Beach no aporta ninguno: sus 30 lotes
> abren muy cerca del catastral (el mayor, 295.928 sobre 508.406 = 58 %).

**2. Propiedades en zona de inundación de riesgo alto**

```sparql
SELECT ?propiedad ?zonaFEMA ?subtipo ?bfe
WHERE {
  ?propiedad td:tieneDatosFEMA ?fema ;
             td:presentaRiesgo ?riesgo .
  ?riesgo a td:RiesgoInundacion ;
          td:categoriaRiesgo "Alto" .
  ?fema td:zonaInundacionFEMA ?zonaFEMA .
  OPTIONAL { ?fema td:subtipoZona ?subtipo }
  OPTIONAL { ?fema td:elevacionBaseInundacion ?bfe }
}
```

> Esperado: **95 propiedades** de las 492 analizadas (zonas AE 79, AH 8, A 7, VE 1).
> La categoría se lee del factor de riesgo derivado, no de la fuente: FEMA NFHL no entrega
> una categoría, entrega la zona.

**3. Lotes redimidos: el dueño pagó y la propiedad salió de subasta** *(sustituye la consulta
de exposición simultánea a inundación y huracán, que hoy no se puede responder — ver 12.2)*

```sparql
SELECT ?parcelID ?pujaInicial ?valorCatastral ?cuando
WHERE {
  ?propiedad td:seSubastaEn ?lote ;
             td:tieneParcelID ?parcelID .
  ?lote td:estadoSeguimiento "Redimida" ;
        td:pujaInicial ?pujaInicial .
  OPTIONAL { ?propiedad td:tieneValoracion ?v . ?v td:valorCatastralTotal ?valorCatastral }
  OPTIONAL { ?obs td:observaA ?lote ; td:estadoNuevo "Redimida" ; td:fechaObservacion ?cuando }
}
ORDER BY DESC(?cuando)
```

> Esperado: **30 lotes**, todos con su observación de cambio fechada. Ejemplo real: Clay,
> lote 1509681, parcela 160823-001039-003-03, puja 1.741,86 sobre un catastral de 18.000,
> pasó de Activa a Redimida el 17-09-2026 a las 22:45.

**4. Propiedades desaconsejadas, con el motivo de su criterio**

```sparql
PREFIX rdfs:<http://www.w3.org/2000/01/rdf-schema#>
SELECT ?parcelID ?margen ?motivo
WHERE {
  ?recomendacion a td:RecomendacionDesaconsejada ;
                 td:aplicaA ?propiedad ;
                 td:sustentadaEn ?criterio .
  OPTIONAL { ?recomendacion td:margenDescuento ?margen }
  ?propiedad td:tieneParcelID ?parcelID .
  ?criterio rdfs:comment ?motivo .
}
```

> Esperado: **1 propiedad** con el umbral en 30 %. Real: Duval, parcela 046282-0000
> (1982 W 16TH ST, Jacksonville), zona X con 0,2 % de probabilidad anual → riesgo moderado,
> y la puja (12.434,01) está **por encima** del catastral (8.663,00): margen −43,5 %.

**5. Propiedades cuyo enlace con la fuente externa no se resolvió** (RF-06)

```sparql
SELECT ?parcelID ?estadoEnlace ?precision
WHERE {
  ?propiedad a td:Propiedad ;
             td:estadoEnlace ?estadoEnlace ;
             td:tieneParcelID ?parcelID .
  OPTIONAL { ?propiedad td:tieneUbicacion ?u . ?u td:precisionUbicacion ?precision }
  FILTER (?estadoEnlace != "resuelto")
}
```

> Esperado: **todas las propiedades de Florida** (2.143), con `estadoEnlace` = `sin_acceso`,
> porque la suscripción de Regrid excluye el estado. La consulta sigue siendo útil por la
> segunda columna: 81 propiedades con ubicación sólo aproximada y 5 no ubicadas son las que
> tienen su zona FEMA en duda.

**6. Propiedades que satisfacen varios criterios del usuario** (riesgo bajo y precio muy por
debajo del catastral)

```sparql
SELECT ?parcelID ?pujaInicial ?valorCatastral
WHERE {
  ?propiedad td:presentaRiesgo   ?riesgo ;
             td:tieneValoracion  ?valoracion ;
             td:seSubastaEn      ?lote ;
             td:tieneParcelID    ?parcelID .
  ?riesgo a td:RiesgoInundacion ; td:categoriaRiesgo "Bajo" .
  ?valoracion td:valorCatastralTotal ?valorCatastral .
  ?lote td:pujaInicial ?pujaInicial ;
        td:estadoSeguimiento "Activa" .
  FILTER (?pujaInicial < 0.6 * ?valorCatastral)
}
ORDER BY ?pujaInicial
```

> Esperado: **282 propiedades** sin filtrar por estado; el filtro `"Activa"` las reduce a las
> que todavía se pueden comprar, que es el caso de uso real.

Las consultas 3 y 4 sustituyen a las redactadas originalmente en el RF-11 (lotes vacantes con
zonificación residencial y restricciones por uso de suelo), que dependían de `Zonificacion`,
`UsoDeSuelo` y `Estructura`, eliminadas en 6.1–6.3. **El RF-11, en la sección 5, todavía
conserva la redacción anterior y sigue pendiente de actualizarse.**

---

## 12. Brechas: lo declarado que hoy no se puede poblar

### 12.1 Datos de parcela (Regrid) — bloqueado en Florida

La suscripción de prueba de Regrid cubre 7 condados, ninguno de Florida. La respuesta es
explícita: `403 — "This area is not included in API trials."` Se verificó con Palm Beach
(`00-42-47-21-02-004-0090`) y Hillsborough; el cliente funciona correctamente contra un
condado habilitado (Dallas, TX), así que **no es un error nuestro sino una limitación del
plan**. Queda sin poblar: `Propietario`, `valorTerreno`, uso del suelo, zonificación, acres,
año de construcción.

*Alternativa gratuita a evaluar:* el archivo **NAL del Departamento de Revenue de Florida**,
que publica el padrón de parcelas del estado, incluidos uso del suelo y valores por parcela.
Cubriría lo mismo sin costo, a cambio de un proceso de carga por condado.

### 12.2 Riesgo de huracán y categoría NRI — no consultados

El borrador atribuía a la clase `FEMA` un `categoriaRiesgoNRI` y un `indiceRiesgoHuracan`.
Ninguna de las dos se consulta: el sistema usa sólo la capa de zonas de inundación (NFHL 28).
Por eso `RiesgoHuracan` queda declarada pero vacía, y la consulta de exposición simultánea a
inundación y huracán **no devuelve nada**; se reemplazó por la consulta 3.

*Alternativa gratuita a evaluar:* el **National Risk Index** de FEMA, que sí publica índices
por huracán y por condado o tracto censal, con API pública. Poblaría `RiesgoHuracan` y
`categoriaRiesgoNRI` sin cambiar el modelo.

### 12.3 Elevación del terreno

`STATIC_BFE` es la **cota base de inundación** en pies (el nivel al que llegaría el agua), no
la altura del terreno; el borrador las confundía al anotar "elevacion 2.10". La elevación del
terreno requeriría otra fuente (el servicio de elevación del USGS es público) y hoy no se usa.

### 12.4 Disponibilidad de las fuentes

Dos incidencias reales, propias del trabajo contra fuentes públicas, que conviene dejar
documentadas porque afectan la reproducibilidad de las cifras:

- **FEMA NFHL cae por intervalos.** Al 30-09-2026 el servicio cortaba la conexión
  (`ConnectionResetError 10054`), por lo que el ejemplo de Palm Beach no pudo completarse con
  su zona y se usó el de Lee, ya analizado. El sistema guarda lo consultado en caché, así que
  una caída no borra lo que ya se tiene, pero sí frena el análisis de lo nuevo.
- **Portales de condado en mantenimiento.** Polk mostraba "Down for Maintenance", y Sarasota y
  Hendry devolvieron 0 fichas en el último barrido. La cobertura de 31 condados es la de los
  portales que respondieron, no la de los que existen.

---

## Anexo A — Mapeo campo del portal → propiedad de la ontología

| Campo en RealAuction | Clase | Propiedad | Poblado |
|---|---|---|---|
| `AID` | LoteDeSubasta | `identificadorPortal` | 2.143 |
| `Case Number` | Caso | `identificadaPorCaso` | 2.143 |
| `Case Type` | LoteDeSubasta | `tipoCaso` | 2.143 |
| `Certificate Number` | Certificado | `identificadaPorCertificado` | 2.047 |
| `Opening Bid` | LoteDeSubasta | `pujaInicial` | 2.143 |
| `Assessed Value` | ValoracionEconomica | `valorCatastralTotal` | 1.459 |
| `Parcel ID` | Propiedad | `tieneParcelID` | 2.085 |
| `Property Address` | Propiedad | `direccion` | 2.143 |
| `Legal Description` | Propiedad | `descripcionLegal` | 2.143 |
| `Fecha Subasta` | Subasta | `fechaSubasta` | 106 jornadas |
| `Hora Subasta` | Subasta | `horaSubasta` | 106 jornadas |
| `URL` | LoteDeSubasta | `urlFicha` | 2.143 |
| `Estado` / `Condado` | Condado | `rdfs:label`, `portalSubastas` | 31 condados |
| *(estado en el portal)* | LoteDeSubasta | `estadoSeguimiento`, `detalleEstado` | 2.143 |
| `FLD_ZONE` (FEMA) | FEMA | `zonaInundacionFEMA` | 492 |
| `ZONE_SUBTY` (FEMA) | FEMA | `subtipoZona` | 492 |
| `SFHA_TF` (FEMA) | FEMA | `esZonaEspecial` | 492 |
| `STATIC_BFE` (FEMA) | FEMA | `elevacionBaseInundacion` | subconjunto de las 492 |
| *(coordenadas)* | Ubicacion | `geo:lat`, `geo:long`, `precisionUbicacion` | 1.318 |

## Anexo B — Pendientes del proyecto

1. Actualizar la sección 5 del RF-11 con las consultas 3 y 4 de este documento.
2. Escribir el archivo OWL con lo declarado en la sección 10 y validarlo con HermiT o Pellet.
3. Escribir el conversor de la base del sistema a Turtle, siguiendo 9.2 y el Anexo A.
4. Decidir sobre las dos alternativas gratuitas de 12.1 y 12.2 (NAL de Florida y NRI de FEMA).
5. Volver a correr el análisis FEMA de Palm Beach cuando el servicio se restablezca, para
   tener el ejemplo del documento sobre la jornada del 14-10-2026.
