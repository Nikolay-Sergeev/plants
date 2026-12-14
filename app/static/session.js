export const feature = (name) => !state.settings || state.settings[`feature_${name}`] !== false;

export const state = { me: null, settings: null };

export const wideLayout = window.matchMedia("(min-width: 48rem)");

export let viewRevision = 0;

export function beginView() { return ++viewRevision; }
