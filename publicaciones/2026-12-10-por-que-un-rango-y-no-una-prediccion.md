---
titulo: Por qué publicamos un rango y no una predicción
fecha: 2026-12-10
area: finanzas
resumen: Probamos un modelo estadístico contra los datos del Banco Central y no le ganó a repetir el último dato. Qué hicimos con ese resultado y qué preguntarle a cualquier proyección.
borrador: no
---

Toda proyección económica parece más seria de lo que es. Un gráfico con una línea que sube o baja transmite certeza, aunque quien lo hizo nunca haya comprobado si acierta. Antes de sumar proyecciones a este sitio hicimos esa comprobación, y el resultado nos llevó a no publicarlas.

## La prueba

Tomamos dos series públicas del Banco Central: las reservas internacionales y la inflación mensual. Ajustamos un modelo estadístico clásico (suavizado exponencial) y lo evaluamos **en el pasado**: "olvidamos" los últimos meses, le pedimos que los proyectara y comparamos con lo que realmente ocurrió. Repetimos varias veces, en distintos momentos.

Lo comparamos contra la referencia más simple posible: **repetir el último dato**. Si un modelo complejo no le gana a esa referencia, no aporta nada.

| Serie | Error del modelo | Error de repetir el último dato |
|---|---|---|
| Reservas, a 4 semanas hábiles | USD 1,10 mil millones | USD 1,11 mil millones |
| Inflación mensual, a 3 meses | 0,70 puntos | 0,48 puntos |

En las reservas, el modelo mejora apenas un 1,4 %. En la inflación, es peor: se equivoca casi un 46 % más que repetir el dato de hoy.

La regla que adoptamos: la línea de un modelo solo se publica si reduce el error al menos un 10 % frente a esa referencia, un margen que evita dar por buena una mejora marginal. Hoy no lo logra en ninguna de las dos series.

## Qué publicamos en su lugar

Un **rango**, que no es una predicción: dónde terminó el dato, a ese mismo plazo, en 8 de cada 10 casos del historial. Por ejemplo, la inflación mensual está hoy en 2,2 % y, a tres meses, el historial reciente la llevó a un rango de entre 1,3 % y 2,8 %. Es una descripción de cuánto suele moverse el dato, no una apuesta sobre hacia dónde va.

Es un rango pobre en un sentido: la inflación mensual tiene solo unas dos decenas de observaciones comparables, así que conviene leerlo como orientativo.

## Por qué no proyectamos otras cosas

El riesgo país es un buen ejemplo. El 10 de julio de 2026 estaba en 402 puntos básicos; el 24 de noviembre llegó a 1.094, y el 4 de diciembre cerró en 923. Un movimiento así es el tipo de cambio de régimen que los modelos simples no anticipan. Algo parecido pasa con el dólar y con la cripto, y por eso no los proyectamos.

## Tres preguntas para cualquier proyección

Si recibe un informe con una proyección, sea nuestro o de otro, vale la pena preguntar:

1. **¿Contra qué se la comparó?** Una proyección que no se midió frente a "repetir el dato de hoy" no demostró nada.
2. **¿Cuántas veces se probó y en qué períodos?** Un acierto aislado no cuenta.
3. **¿Qué pasa cuando se equivoca?** Un buen análisis dice cuánto y cuándo suele fallar.

Los gráficos con los rangos y los resultados de la prueba están en la sección de [indicadores](../../indicadores/), con las precauciones para leerlos. No son predicciones ni recomendaciones de inversión. Si algún día el modelo supera el umbral, su línea aparecerá sola, con la misma prueba al lado.

*Fuentes: Banco Central de la República Argentina (reservas e inflación) y ArgentinaDatos (riesgo país). Datos al 5 de diciembre de 2026.*
