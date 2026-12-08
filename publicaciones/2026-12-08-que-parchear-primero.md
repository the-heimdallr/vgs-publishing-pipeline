---
titulo: Qué parchear primero: lo que ya se está explotando
fecha: 2026-12-08
area: ciberdefensa
resumen: Cada año se publican miles de vulnerabilidades y ninguna organización puede corregirlas todas. Un filtro público y gratuito separa las que ya se usan en ataques reales.
borrador: no
---

Ningún equipo de seguridad puede corregir todas las vulnerabilidades que se publican. La pregunta útil no es "¿cuáles existen?", sino "¿cuáles se están usando contra organizaciones como la nuestra?". Para responderla hay un filtro público, gratuito y mantenido por una agencia oficial.

## Qué es el catálogo KEV

La agencia de ciberseguridad de Estados Unidos (CISA) mantiene el catálogo de vulnerabilidades explotadas conocidas, conocido como KEV. Solo entra una falla cuando hay evidencia de que ya se usa en ataques reales. No mide qué tan grave es en el papel: mide si alguien ya la está aprovechando. Las agencias federales estadounidenses tienen la obligación de corregir lo que figura ahí en los plazos que fija CISA, y el resto de las organizaciones puede usarlo como lista de prioridades.

## Qué muestran los datos hoy

Con el catálogo al 5 de diciembre de 2026:

- Contiene **1.814** vulnerabilidades en total.
- En el último año se sumaron **347**, de **135** fabricantes distintos.
- En los últimos 30 días hubo **46** altas.
- En las últimas 26 semanas, la mediana fue de **7 altas por semana**, con un máximo de **18** en una sola semana.
- En el último año, los fabricantes con más altas fueron Microsoft (43), Cisco (23), Google (11) y Apple (11).

La conclusión práctica es que el ritmo no es parejo: hay semanas tranquilas y semanas con más del doble de lo habitual. Un proceso de parcheo pensado para "un lote por mes" llega tarde justamente en las semanas que más importan.

## Tres acciones concretas

1. **Cruce su inventario con el catálogo.** Si no sabe qué fabricantes y productos tiene, no puede saber cuáles de las altas semanales le tocan. El inventario es la condición previa a todo lo demás.
2. **Empiece por lo que está expuesto a internet.** Una falla explotada en un equipo accesible desde afuera pasa por delante de cualquier otra, sin importar su puntaje técnico.
3. **Mida el tiempo entre el alta en el catálogo y la corrección.** Es un número simple, que se puede reportar a la dirección y que muestra si el proceso mejora o empeora.

## Límites a tener en cuenta

El catálogo refleja lo que se conoce y se confirma: una falla puede explotarse antes de figurar, y que algo no esté en la lista no significa que sea seguro. Tampoco está pensado para todos los sectores por igual. Es un punto de partida para priorizar, no una garantía.

Los gráficos con el ritmo semanal y los fabricantes con más altas se actualizan a diario en la sección de [indicadores](../../indicadores/) del sitio.

*Fuente: catálogo KEV de CISA, consultado el 5 de diciembre de 2026.*
