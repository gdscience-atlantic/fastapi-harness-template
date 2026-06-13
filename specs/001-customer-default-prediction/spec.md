# Spec — Prediccion de riesgo de mora de clientes

> Fase 1 (Especificacion). El QUE y el POR QUE. **Sin tecnologia**: nada de frameworks,
> rutas de servicio, tablas ni librerias. Todo requisito debe ser observable/testeable.

- **ID:** 001-customer-default-prediction
- **Estado:** Borrador
- **Autor / fecha:** Nicolas Rodriguez — 2026-06-12

---

## 1. Problema

Una empresa de servicios públicos (acueducto/gas, ~1,3 millones de clientes) recibe
solicitudes de crédito de sus clientes y necesita decidir rápidamente si aprobarlas o
rechazarlas. La decisión se basa en el riesgo de que ese cliente incumpla su próxima
obligación de pago (mora el mes siguiente). Hoy ese proceso es manual y no escala: con
un volumen alto de solicitudes simultáneas, los analistas no pueden evaluar cada caso
individualmente en tiempo razonable.

Adicionalmente, las regulaciones y buenas prácticas de crédito exigen que la empresa
pueda **explicar** por qué una solicitud fue aprobada o rechazada, indicando qué
variables del perfil del cliente influyeron más en la decisión.

La empresa dispone de datos históricos de clientes (atributos transaccionales,
crediticios y de comportamiento de servicio) almacenados en archivos planos. Necesita:

1. Incorporar esos datos al sistema y mantenerlos actualizados.
2. Procesar **lotes de solicitudes de crédito** de forma automática, produciendo para
   cada solicitud: una recomendación (aprobar / rechazar), la probabilidad de mora, y
   una explicación de las variables que más influyeron.
3. Poner esos resultados a disposición de los analistas para revisión y acción.

**Por qué ahora:** el volumen de solicitudes supera la capacidad de evaluación manual.
Un servicio de aprobación automática con explicabilidad permite que los analistas se
concentren en los casos limítrofes o de alta incertidumbre, acelerando el ciclo de
crédito sin perder trazabilidad regulatoria.

---

## 2. Usuarios / actores

| Actor | Descripción | Objetivo principal |
|---|---|---|
| **Analista de riesgo** | Profesional que evalúa y aprueba solicitudes de crédito. Puede no tener perfil técnico. | Recibir los resultados del lote procesado (recomendación + probabilidad + explicación) y tomar la decisión final sobre cada solicitud. |
| **Administrador del sistema** | Perfil técnico que gestiona los datos y el modelo de predicción. | Cargar nuevos datos históricos y mantener el modelo actualizado. |
| **Sistema de solicitudes** (actor externo) | Sistema interno que concentra las solicitudes de crédito de los clientes (CRM, portal, etc.). | Enviar lotes de solicitudes al sistema de predicción y recibir los resultados para mostrarlos o enrutarlos a los analistas. |

---

## 3. Historias de usuario

### Historias del Analista de riesgo

- Como **analista de riesgo**, quiero **recibir los resultados de un lote de solicitudes
  procesadas** (recomendación, probabilidad de mora y explicación por solicitud), para
  **revisar y confirmar las decisiones de crédito sin tener que evaluar cada caso
  manualmente desde cero**.

- Como **analista de riesgo**, quiero **ver qué variables del perfil del cliente
  influyeron en la recomendación y en qué magnitud**, para **entender la razón de la
  aprobación o rechazo y poder justificarla ante el cliente si es necesario**.

- Como **analista de riesgo**, quiero **que el sistema me indique cuando un cliente no
  tiene historial disponible**, para **no tomar decisiones basadas en predicciones sin
  respaldo de datos**.

### Historias del Administrador del sistema

- Como **administrador**, quiero **cargar un archivo con datos históricos de clientes**,
  para **que el sistema disponga de información actualizada sin necesidad de acceder
  directamente al almacenamiento interno**.

- Como **administrador**, quiero **que el sistema valide el formato y la completitud del
  archivo antes de aceptarlo**, para **detectar problemas de datos temprano y no
  corromper la información existente**.

- Como **administrador**, quiero **saber cuántos registros fueron aceptados y cuántos
  rechazados tras una carga**, para **confirmar que los datos ingresaron correctamente**.

- Como **administrador**, quiero **poder solicitar que el modelo de predicción se
  (re)entrene con los datos disponibles en segundo plano**, para **no bloquear la
  operación del sistema mientras el entrenamiento corre y recibir confirmación cuando
  haya terminado**.

### Historias comunes (todos los usuarios)

- Como **usuario del sistema** (analista o administrador), quiero **autenticarme con
  mis credenciales**, para **acceder solo a las operaciones que me corresponden según
  mi rol**.

---

## 4. Requisitos funcionales

### Gestión de datos históricos

- **RF1:** El sistema debe permitir la carga de datos históricos de clientes a partir de
  uno o más archivos en el formato definido en §9.

- **RF2:** Al recibir un archivo de datos, el sistema debe validar que contiene las
  columnas mínimas requeridas (ver §9) y que los valores críticos no estén ausentes. Si
  la validación falla, debe rechazar el archivo e informar los motivos.

- **RF3:** El sistema debe reportar, tras cada carga exitosa, el número de registros
  incorporados y el número de registros descartados por errores de formato o valores
  inválidos.

- **RF4:** El sistema debe permitir cargas incrementales: los nuevos registros actualizan
  el perfil del cliente si ya existe (sobreescritura del snapshot por `customer_id`), o
  lo crean si es nuevo.

### Modelo de predicción y entrenamiento

- **RF5:** El sistema debe exponer una operación para (re)entrenar el modelo de predicción
  usando todos los datos históricos disponibles. El entrenamiento se ejecuta en segundo
  plano (cola de tareas) sin bloquear otras operaciones del sistema.

- **RF6:** El sistema debe permitir consultar el estado del entrenamiento en curso
  (pendiente / en proceso / completado / fallido) e informar cuándo el nuevo modelo
  quedó disponible.

- **RF7:** El sistema debe mantener en todo momento al menos un modelo entrenado y listo
  para predecir. Si no existe ningún modelo entrenado, las operaciones de predicción
  deben informarlo y negarse a responder.

### Procesamiento de solicitudes de crédito en lote

- **RF8:** El sistema debe aceptar un lote de identificadores de clientes (solicitudes
  de crédito) y procesarlos de forma asíncrona, encolando el trabajo para no bloquear
  al solicitante.

- **RF9:** El sistema debe permitir consultar el estado de un lote enviado (pendiente /
  en proceso / completado / fallido con motivo) y recuperar los resultados cuando esté
  listo.

- **RF10:** Por cada cliente en el lote, el resultado debe incluir:
  (a) recomendación de crédito: **aprobar** o **rechazar**,
  (b) probabilidad de mora expresada como valor entre 0 y 1,
  (c) explicación de las variables que más influyeron en la decisión, con su magnitud
      relativa (las variables que más empujaron hacia aprobar y las que más empujaron
      hacia rechazar),
  (d) metadatos: `customer_id`, timestamp de la predicción, versión o fecha del modelo
      usado.

- **RF11:** Si un cliente del lote no tiene datos históricos en el sistema, su resultado
  debe indicarlo explícitamente (sin historial disponible) sin devolver una predicción
  fabricada.

- **RF12:** El sistema debe soportar lotes de al menos varios miles de clientes. El
  tiempo de procesamiento total del lote puede ser mayor que el de una consulta
  individual, pero los resultados deben estar disponibles para consulta sin que el
  solicitante mantenga la conexión abierta. El SLA es < 5 minutos para lotes de hasta
  10 000 solicitudes.

### Autenticación y control de acceso

- **RF14:** El sistema debe requerir autenticación para todas las operaciones. Los
  usuarios no autenticados deben recibir un rechazo explícito.

- **RF15:** El sistema debe distinguir dos roles:
  - **Administrador:** puede cargar archivos de datos y solicitar el entrenamiento del
    modelo. También puede consultar resultados de lotes.
  - **Analista de riesgo:** puede consultar el estado e resultados de los lotes de
    solicitudes. No puede cargar datos ni entrenar el modelo.

- **RF16:** Un usuario no debe poder acceder a operaciones fuera de su rol. Si lo
  intenta, el sistema debe rechazar la petición con un mensaje indicando falta de
  permisos.

### Observabilidad y trazabilidad

- **RF13:** El sistema debe registrar cada lote procesado y sus resultados (identificador
  de lote, clientes incluidos, resultados, timestamp) para permitir auditorías
  posteriores. Los registros se conservan permanentemente en base de datos. Los analistas
  y administradores autenticados pueden consultarlos.

---

## 5. Criterios de aceptacion

- **CA1 (RF1, RF2):** Dado un archivo con el formato correcto y columnas completas,
  cuando el administrador lo carga, entonces el sistema lo acepta e informa el número
  de registros incorporados.

- **CA2 (RF2):** Dado un archivo al que le faltan columnas obligatorias o con formato
  incorrecto, cuando el administrador intenta cargarlo, entonces el sistema lo rechaza
  completamente, no modifica los datos existentes, e informa cuáles son los problemas
  encontrados.

- **CA3 (RF3):** Dado un archivo con mezcla de filas válidas e inválidas, cuando el
  administrador lo carga, entonces el sistema incorpora las filas válidas, descarta las
  inválidas y devuelve el conteo de cada grupo junto con la descripción de los errores
  por fila inválida.

- **CA4 (RF4):** Dado que ya existe el perfil de un cliente en el sistema, cuando se
  carga un archivo que incluye ese mismo `customer_id` con datos actualizados, entonces
  el perfil se sobreescribe con los nuevos valores y no se crean duplicados.

- **CA5 (RF5, RF6):** Dado que existen datos históricos cargados, cuando el
  administrador solicita el entrenamiento del modelo, entonces el sistema encola el
  trabajo, responde inmediatamente confirmando que está en cola, y al concluir el modelo
  queda disponible para predicciones.

- **CA6 (RF6):** Dado que se inició un entrenamiento, cuando el administrador o sistema
  consulta su estado durante el proceso, entonces recibe una respuesta indicando que está
  en curso; al terminar, indica que está completado con la fecha del nuevo modelo.

- **CA7 (RF7):** Dado que no se ha entrenado ningún modelo, cuando se envía un lote de
  solicitudes, entonces el sistema rechaza el lote indicando que no existe un modelo
  disponible.

- **CA8 (RF8, RF9):** Dado un lote de 100 `customer_id` enviado al sistema con modelo
  disponible, cuando el sistema lo encola y procesa, entonces se puede consultar el
  estado (pendiente → en proceso → completado) y al completarse están disponibles los
  resultados de los 100 clientes.

- **CA9 (RF10):** Dado el resultado de una predicción individual dentro de un lote,
  cuando se examina, entonces contiene: recomendación (aprobar/rechazar), probabilidad
  de mora, al menos 3 variables que influyeron en la decisión con su dirección
  (aumenta/disminuye el riesgo) y magnitud relativa, `customer_id`, timestamp y versión
  del modelo.

- **CA10 (RF11):** Dado un `customer_id` que no existe en los datos cargados, cuando
  está incluido en un lote, entonces su resultado indica "sin historial disponible" y
  no contiene recomendación ni probabilidad.

- **CA11 (RF13):** Dado que se procesaron varios lotes, cuando un administrador consulta
  el historial de actividad, entonces puede ver cada lote con su identificador, fecha,
  número de solicitudes procesadas y estado final.

- **CA12 (RF12, SLA):** Dado un lote de 10 000 solicitudes y un modelo entrenado
  disponible, cuando se encola y procesa, entonces todos los resultados están disponibles
  en menos de 5 minutos desde que el sistema comenzó a procesarlo.

- **CA13 (RF14):** Dado un usuario no autenticado, cuando intenta cualquier operación
  del sistema, entonces recibe un rechazo explícito y no obtiene datos ni resultados.

- **CA14 (RF15, RF16):** Dado un analista de riesgo autenticado, cuando intenta cargar
  datos o solicitar entrenamiento del modelo, entonces el sistema rechaza la petición
  indicando falta de permisos; cuando consulta resultados de lotes, la operación es
  exitosa.

---

## 6. Fuera de alcance

Los siguientes elementos quedan **explicitamente excluidos** de esta especificacion:

1. **Interfaz grafica de usuario (UI/dashboard):** el sistema es un servicio; cualquier
   visualizacion es responsabilidad de quien lo consuma.

2. **Selección o comparación de algoritmos de modelado:** el tipo de modelo predictivo
   y la técnica de explicabilidad a usar son decisiones técnicas que pertenecen al plan.

3. **Interfaz gráfica para analistas:** el sistema expone sus capacidades como servicio;
   cualquier visualización o dashboard es responsabilidad de quien consuma la API.

5. **Notificaciones automáticas:** el sistema no envía alertas ni correos al completar
   un lote. El sistema de solicitudes es responsable de consultar el estado y notificar.

6. **Integración directa con fuentes de datos externas (bases de datos, APIs de
   terceros):** la única forma de ingresar datos históricos es mediante la carga de
   archivos en el formato definido.

---

## 7. Preguntas abiertas

- **[RESUELTO: Columnas obligatorias]** El esquema del archivo está definido en §9.
  Las 15 columnas son obligatorias para entrenamiento; para predicción, `defaulted_next_month`
  no se incluye (es la salida que se predice).

- **[RESUELTO: Identificador del cliente]** La columna `customer_id` es el identificador
  único y estable. El tipo exacto (numérico vs. alfanumérico) es flexible; el sistema lo
  trata como llave opaca.

- **[RESUELTO: Variable objetivo]** `defaulted_next_month` ya viene precalculada en los
  datos históricos. No hay que derivarla.

- **[RESUELTO: Modo de entrenamiento]** El entrenamiento se ejecuta en segundo plano
  (cola de tareas), no síncrono. El solicitante recibe confirmación inmediata de que el
  trabajo fue encolado y puede consultar el estado hasta que complete.

- **[RESUELTO: Predicción en lote]** El flujo principal es por lotes: se envía un
  conjunto de `customer_id` (solicitudes de crédito), el sistema los procesa
  asincrónicamente y los resultados quedan disponibles para consulta.

- **[RESUELTO: Explicabilidad (XAI)]** Requerida. Cada resultado debe incluir las
  variables que más influyeron en la decisión con su dirección (aumenta/disminuye el
  riesgo) y magnitud relativa. Es un requisito de negocio y potencialmente regulatorio
  para crédito.

- **[RESUELTO: Volumen]** ~1,3 millones de clientes en los datos históricos. Los lotes
  de solicitudes pueden ser de miles de clientes a la vez.

- **[RESUELTO: SLA del lote]** El sistema debe procesar un lote de hasta 10 000
  solicitudes en menos de 5 minutos. Este valor es el estándar de la industria para
  scoring de crédito con modelos de árbol + explicabilidad (SHAP). Lotes más grandes
  pueden tomar proporcionalmente más tiempo; no hay un tope máximo de tamaño de lote,
  pero el SLA formal aplica a lotes de hasta 10 000.

- **[RESUELTO: Retención de predicciones]** Los registros de lotes y predicciones se
  conservan permanentemente en base de datos. No hay política de expiración.

- **[RESUELTO: Autenticación]** Requerida desde v1. Los analistas y administradores
  acceden directamente al sistema con sus credenciales. El sistema gestiona dos roles:
  **administrador** (carga de datos, entrenamiento) y **analista de riesgo** (consulta
  de solicitudes y resultados de predicción). Ver §3 actualizado.

- **[NECESITA ACLARACION: Volumen de datos esperado]** ¿Cuantos clientes distintos y
  cuantos registros transaccionales se esperan en los archivos? Esto afecta las
  expectativas de tiempo de carga y entrenamiento.

- **[NECESITA ACLARACION: Frecuencia de actualizacion de datos y reentrenamiento]**
  ¿Con que periodicidad se espera cargar nuevos datos y reentrenar el modelo? ¿Es un
  proceso diario, semanal, bajo demanda?

- **[NECESITA ACLARACION: Actualizacion vs. adicion de registros existentes]** (ver RF4)
  ¿Si se carga un archivo con un registro para un cliente que ya existe, ese registro
  se agrega como nuevo o actualiza el existente?

- **[NECESITA ACLARACION: Modo de entrenamiento (sincrono vs. asincrono)]** (ver RF8)
  ¿El entrenamiento debe completarse antes de devolver la respuesta al solicitante, o
  puede ejecutarse en segundo plano?

- **[NECESITA ACLARACION: SLA de tiempo de respuesta para prediccion]** (ver RF12)
  ¿Existe un tiempo maximo aceptable de respuesta por consulta de prediccion?

- **[NECESITA ACLARACION: Retencion del historial de predicciones]** (ver RF13) ¿Por
  cuanto tiempo deben conservarse los registros de predicciones realizadas? ¿Quienes
  pueden consultarlos?

- **[NECESITA ACLARACION: Autenticacion y control de acceso]** (ver seccion 6, punto 3)
  ¿Se requiere distinguir roles (administrador vs. analista vs. sistema integrador)
  desde el primer despliegue, o el control de acceso es una fase posterior?

- **[NECESITA ACLARACION: Explicabilidad de la prediccion]** (ver seccion 6, punto 6)
  ¿Hay alguna obligacion regulatoria o de negocio de informar al cliente o al analista
  las razones de la clasificacion de riesgo?

- **[NECESITA ACLARACION: Prediccion en lote]** (ver seccion 6, punto 7) ¿Se necesita
  poder obtener predicciones para multiples clientes en una sola operacion?

---

## 9. Esquema del archivo de datos (resuelto)

Los archivos de datos históricos contienen **una fila por cliente** con las siguientes
columnas. Todas son obligatorias para que el sistema acepte el registro:

| Columna | Tipo esperado | Descripción de negocio |
|---|---|---|
| `customer_id` | Identificador (numérico o alfanumérico) | Código único y estable del cliente. Es la llave para relacionar predicciones con clientes. |
| `stratum` | Entero (1–6) | Estrato socioeconómico del cliente según clasificación local. |
| `city` | Texto | Ciudad o municipio de radicación del contrato. |
| `contract_type` | Texto categórico | Tipo de contrato del servicio público (p.ej. residencial, comercial, industrial). |
| `months_as_customer` | Entero ≥ 0 | Antigüedad del cliente en meses desde la activación del contrato. |
| `avg_monthly_consumption_m3` | Decimal ≥ 0 | Promedio de consumo mensual en metros cúbicos. |
| `last_3_invoices_paid` | Entero 0–3 | Número de las últimas 3 facturas que el cliente pagó efectivamente. |
| `days_overdue_last_invoice` | Entero ≥ 0 | Días de mora acumulados en la última factura emitida. 0 = pagó a tiempo. |
| `total_debt_cop` | Decimal ≥ 0 | Deuda total vigente del cliente expresada en pesos colombianos (COP). |
| `num_payment_agreements` | Entero ≥ 0 | Número de acuerdos de pago que el cliente ha suscrito históricamente. |
| `had_service_cut` | Booleano (0/1 o true/false) | Indica si el cliente tuvo corte de servicio en algún momento de su historial. |
| `last_contact_channel` | Texto categórico | Último canal por el que el cliente contactó a la empresa (p.ej. app, call center, oficina, web). |
| `pqr_last_6months` | Entero ≥ 0 | Número de peticiones, quejas o recursos (PQR) radicadas en los últimos 6 meses. |
| `consumption_trend` | Texto categórico o numérico | Tendencia de consumo observada: p.ej. creciente, estable, decreciente. |
| `defaulted_next_month` | Booleano (0/1) | **Variable objetivo:** indica si el cliente entró en mora el mes siguiente. 1 = en mora, 0 = al día. Esta columna está presente en los archivos históricos (entrenamiento) y **ausente** en los archivos de clientes para los que se solicita predicción. |

**Notas de negocio resueltas:**
- La etiqueta de mora (`defaulted_next_month`) ya viene precalculada en los datos
  históricos. No es necesario derivarla.
- El identificador `customer_id` es único y estable; es la entrada de la operación de
  predicción.
- El archivo puede contener múltiples clientes; cada fila es un cliente distinto
  (no es una serie temporal de transacciones por cliente, sino un snapshot de atributos
  consolidados por cliente).

---

## 8. Métricas de éxito

- Un lote de solicitudes de crédito es procesado completamente dentro del SLA acordado
  (pendiente de definición exacta, ver §7).
- La tasa de solicitudes dentro de un lote que devuelven resultado válido (predicción +
  explicabilidad) es superior al 99 % para clientes con historial disponible.
- Cada resultado incluye al menos las 5 variables de mayor influencia con su dirección y
  magnitud relativa, de forma que un analista pueda justificar la decisión.
- Tras una carga de datos y reentrenamiento, las predicciones reflejan los nuevos datos
  (verificable comparando resultados antes y después con un cliente cuyo perfil cambió).
- El administrador puede completar el ciclo completo (carga de archivo → entrenamiento →
  lote de solicitudes → resultados disponibles) sin asistencia técnica, siguiendo la
  documentación del servicio.
