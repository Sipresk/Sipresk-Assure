export type Lang = "en" | "fr";

const D: Record<string, [string, string]> = {
  dashboard: ["Dashboard", "Tableau de bord"],
  systems: ["System registry", "Registre des systèmes"],
  intake: ["Frameworks and intake", "Cadres et réception"],
  graph: ["Governance graph", "Graphe de gouvernance"],
  findings: ["Findings", "Constats"],
  review: ["Review queue", "File d'examen"],
  monitoring: ["Risk monitoring", "Surveillance des risques"],
  impact: ["Change impact", "Incidence des changements"],
  tickets: ["Alerts and tickets", "Alertes et billets"],
  audit: ["Audit log", "Journal d'audit"],
  trace: ["Trace explorer", "Traçabilité"],
  register: ["Public register export", "Exportation au registre public"],
  aimodel: ["AI model", "Modèle d'IA"],
  gcregister: ["GC AI Register (real data)", "Registre de l'IA du GC (données réelles)"],
  privacy: ["Privacy guard", "Protection des renseignements"],
  overview: ["OVERVIEW", "APERÇU"], governance: ["GOVERNANCE", "GOUVERNANCE"], operations: ["OPERATIONS", "OPÉRATIONS"],
  assurance: ["ASSURANCE", "ASSURANCE"],
  signedInAs: ["Signed in as", "Connecté en tant que"],
  met: ["Met", "Respecté"], partial: ["Partially met", "Partiellement respecté"], notmet: ["Not met", "Non respecté"],
  na: ["Not applicable", "Sans objet"], unable: ["Unable to determine", "Impossible à déterminer"],
  score: ["Compliance score", "Taux de conformité"], openTickets: ["Open tickets", "Billets ouverts"],
  toReview: ["Waiting for review", "En attente d'examen"], notMetCount: ["Controls not met", "Contrôles non respectés"],
  systemsCount: ["Registered AI systems", "Systèmes d'IA inscrits"], alerts: ["Recent alerts", "Alertes récentes"],
  loading: ["Loading…", "Chargement…"],
};

export const t = (k: string, lang: Lang) => (D[k] ? D[k][lang === "fr" ? 1 : 0] : k);
