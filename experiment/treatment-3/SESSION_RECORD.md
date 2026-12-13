# Registro de la sesión T3 (Kiro con los cinco Skills)

Plantilla del registro que exige R23.4 de `.kiro/specs/skills-anteproyecto-compliance/requirements.md`: la sesión de T3 se ejecuta en Kiro IDE con los cinco Skills instalados en `.kiro/skills/` de una copia limpia del Monolito_Referencia (FAS-3 y FAS-4 del anteproyecto; OE4).

Solo Luis ejecuta Kiro IDE (suposición S-8). El agente no inventa ni simula este contenido. Mientras una sección lleve la marca `PENDIENTE (acción del usuario)`, la sesión T3 no está registrada y el informe de evaluación no puede declarar T3 como sesión real de Kiro.

Cómo completarlo: sustituye la marca de cada sección por el dato real. Es una sola ejecución por tratamiento. Los cinco encabezados `##` siguientes son obligatorios y no deben cambiar de nombre; `experiment/scripts/build_provenance.py` lee de aquí los archivos que produjo la sesión.

## Versión de Kiro

PENDIENTE (acción del usuario)

## Fecha

PENDIENTE (acción del usuario)

## Prompt

PENDIENTE (acción del usuario)

## Skills activados en `.kiro/skills/` de la copia limpia

Una línea por Skill, con su carpeta y la forma de activación (`automática` o `/<skill>`).

- PENDIENTE (acción del usuario)

## Archivos producidos

Una línea por archivo, como elemento de lista, con su ruta relativa a `experiment/treatment-3/session-workspace/` entre comillas invertidas.

- PENDIENTE (acción del usuario)

## Ediciones manuales posteriores

Opcional. Si editaste a mano un archivo después de la sesión, anota su ruta y la diferencia. Si no hubo ediciones, escribe `Ninguna`.

## Verificación

La estructura (los cinco encabezados presentes y con contenido) se comprueba siempre con la suite normal. La puerta final exige además que ninguna de las cinco secciones conserve `PENDIENTE`:

```powershell
$env:REQUIRE_USER_EVIDENCE="1"; python -m pytest skills/_test_support/test_kiro_sessions_record.py -q
```
