# Semantic configuration UI evidence

The captures use the same production `review_semantic.js` panel, fixed local API state, configured model (`deepseek-chat`), task preview, viewport (`1280x720`), light theme, locale (`en-US`) and timezone (`UTC`). No provider or manuscript request was made.

- **Before**: baseline revision `62430669fc055803b31407be6be0a5bc8aa95519`, [before.png](https://github.com/jinghonh/LaTeX-Review/blob/a033a0f57a8f2391beff926e079b2c74a79d30e3/Docs/design/writing-check/evidence/semantic-config-ui/before.png). The panel showed the model and budget but did not show the effective provider or thinking mode.
- **After**: ticket commit `4aaa8bad1b8695905736f52cfade54aa55b7a454`, [after.png](https://github.com/jinghonh/LaTeX-Review/blob/a033a0f57a8f2391beff926e079b2c74a79d30e3/Docs/design/writing-check/evidence/semantic-config-ui/after.png). The panel shows `provider: deepseek` and `thinking: disabled` beside the budget.
