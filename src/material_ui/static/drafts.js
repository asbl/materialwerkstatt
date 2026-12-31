// Die Entwurfsablage liegt im Editorpaket (src/editor-app/src/entwuerfe.js).
let speicher;
const entwuerfe = () => speicher ||= window.MaterialEditor.entwurfsSpeicher("material-ui:draft");

export const readDrafts = (...args) => entwuerfe().readDrafts(...args);
export const readDraft = (...args) => entwuerfe().readDraft(...args);
export const writeDraft = (...args) => entwuerfe().writeDraft(...args);
export const removeDraft = (...args) => entwuerfe().removeDraft(...args);
