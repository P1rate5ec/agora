<#-- Under every sign-in page (an empty hook in the parent theme): on the pages that ask for the second step, and where a
     sign-in ends, say what to do without it. -->
<#macro content>
<#if ["login-otp", "webauthn-authenticate", "login-recovery-authn-code-input", "select-authenticator", "error"]?seq_contains(pageId!"")>
<div id="agora-help">
  <#if (pageId!"") == "login-recovery-authn-code-input">
  <p>${msg("agoraHelpNumber")}</p>
  <#elseif (pageId!"") != "error">
  <p><#if auth?has_content && auth.showTryAnotherWayLink()>${msg("agoraHelpOtherWay")}<#else>${msg("agoraHelpCodes")}</#if></p>
  </#if>
  <p>${msg("agoraHelpLost")} <a href="${properties.contactUrl}">${msg("agoraHelpContact")}</a></p>
</div>
</#if>
</#macro>
