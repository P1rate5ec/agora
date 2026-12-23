/**
 * Runs before first paint (root layout). The server cannot know who is signed in (the session lives in this tab), so it
 * sends the landing page to everyone; this marks a tab that is about to leave for /home or /settings, and entry.css then
 * shows the loading mark instead of a flash of the landing page. LandingGate removes the mark when the session turns out
 * to be over. Only the presence of the stored session is read, never its content.
 */
export const LEAVING_ATTR = "data-landing-leaving";
export const LANDING_BOOT_SCRIPT = `try{if(location.pathname==="/"&&(sessionStorage.getItem("agora.session")||/[?&]feed=(linked|error)(&|$)/.test(location.search)))document.documentElement.setAttribute("${LEAVING_ATTR}","1")}catch(e){}`;
