import { handleContact } from './handler.mjs';
export default { fetch: (request, env) => handleContact(request, env) };
