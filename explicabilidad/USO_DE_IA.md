# Uso de IA generativa

Se usó Claude Code (Claude Sonnet 5.5) para modificar los scripts de las misiones, crear las páginas Explicabilidad, Ayuda y Acerca de, la exportación CSV del backtesting y el flujo de publicación; y para extender la explicación a todos los modelos del sistema base (`sistema_base.py`), a pedido con el prompt «sí, haz que se cubra todo».

Criterios de aceptación de las funciones completadas:
- Exportación CSV (K): descarga las series visibles con fecha y valor; coincide con la tabla; operable con teclado; ES/EN.
- Ayuda y Acerca de (N): accesibles desde el menú; explican fichas, semáforo y límites; incluyen aviso y licencia; ES/EN.

Verificación automática: validador del contrato y pruebas unitarias (`node --test "tests/unit/*.test.mjs"`).
Pendiente: verificación por cada integrante.
