// Run only the registry's original pager control in its own JavaScript world.
// No request construction, verification bypass, source rewriting or data transfer.
(() => {
  const source='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
  if(location.href!==source || window!==top)return;
  document.addEventListener('cc-ok-native-pager',event=>{
    if(location.href!==source)return;
    const data=event.detail;
    if(event.target!==document || !event.cancelable || !data ||
       !Number.isSafeInteger(data.from) || !Number.isSafeInteger(data.to) ||
       data.from<1 || data.from>40 || data.to<1 || data.to>40 ||
       !(data.to===data.from+1 || data.from>1 && data.to===1))return;
    const main=document.querySelector('main')||document.body;
    if(!main || /please wait for security verification|complete the verification|verify (?:that )?you are human|access denied/im.test(main.innerText))return;
    const grid=main.querySelector('[id$="_EntityGridView"]');
    const pagers=[...main.querySelectorAll('.AspNet-GridView-Pagination')];
    if(!grid || pagers.length!==1)return;
    const pager=pagers[0],current=[...pager.querySelectorAll('span')].filter(e=>/^\d+$/.test(e.innerText.trim()));
    if(current.length!==1 || Number(current[0].innerText.trim())!==data.from)return;
    const pattern=/^javascript:__doPostBack\('([^']+\$EntityGridView)','Page\$(\d+|First)'\)$/;
    const links=[...pager.querySelectorAll('a')].filter(link=>{
      const parsed=pattern.exec(link.getAttribute('href')||'');
      return parsed && parsed[1].replace(/\$/g,'_')===grid.id &&
        (parsed[2]===String(data.to) || data.to===1 && parsed[2]==='First') &&
        link.getClientRects().length && !link.closest('[aria-disabled="true"],[inert]');
    });
    // The source can show both First and an ellipsis to page1. Both have
    // already been bound to this same grid and the identical requested page.
    if(!links.length)return;
    // Cancel only this private acknowledgement event. The original pager's
    // click, onsubmit and source verification handlers run unchanged.
    event.preventDefault();links[0].click();
  });
})();
