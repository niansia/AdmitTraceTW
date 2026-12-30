import rules from "./rules.js";
import { answer, purge } from "./submit.js";

export default {
  fetch: (request, env) => answer(request, env, rules, { cache: caches.default }),
  scheduled: (event, env) => purge(env.DB, rules),
};
