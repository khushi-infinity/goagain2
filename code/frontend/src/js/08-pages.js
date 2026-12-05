/* ==========================================================================
   SynthForge — page-level actions
   ========================================================================== */
'use strict';
SF.act.newGeneration = () => {
  const st = SF.state; const had = st.wizard.schema || st.wizard.project.name;
  const go = () => { st.wizard = SF.newWizard(st.settings); st.ui.entity = null; st.ui.field = null; SF.runtime.preview = null; SF.go('new'); };
  if (had) SF.confirm('Start a new generation?', 'Your current configuration will be cleared from this browser. Export it from step 5 first if you want to keep it.', 'Start new', go, true);
  else go();
};
