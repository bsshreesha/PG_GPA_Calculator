(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  function initAlerts(root = document) {
    $$('.toast-stack .alert', root).forEach((alert, index) => {
      if (alert.dataset.autoDismissBound) return;
      alert.dataset.autoDismissBound = '1';
      alert.setAttribute('role', 'status');
      const dismiss = () => {
        if (!alert.isConnected) return;
        if (window.bootstrap?.Alert) {
          window.bootstrap.Alert.getOrCreateInstance(alert).close();
        } else {
          alert.classList.remove('show');
          window.setTimeout(() => alert.remove(), 220);
        }
      };
      let timer = window.setTimeout(dismiss, 5200 + index * 350);
      // Give users time to read longer messages without making notifications permanent.
      alert.addEventListener('mouseenter', () => window.clearTimeout(timer), { once: true });
      alert.addEventListener('mouseleave', () => { if (alert.isConnected) timer = window.setTimeout(dismiss, 1800); });
      alert.querySelector('.btn-close')?.addEventListener('click', () => window.clearTimeout(timer));
    });
  }


  function initAdminFilePickers(root = document) {
    $$('[data-file-upload]', root).forEach(box => {
      if (box.dataset.bound === '1') return;
      box.dataset.bound = '1';
      const input = $('input[type="file"]', box), list = $('[data-file-list]', box);
      const form = input?.form;
      if (!input) return;
      const maxBytes = 30 * 1024 * 1024, maxFiles = 5;
      const allowed = ['pdf', 'docx', 'ppt', 'pptx'];
      const humanSize = bytes => bytes < 1024*1024 ? `${(bytes/1024).toFixed(0)} KB` : `${(bytes/(1024*1024)).toFixed(2)} MB`;
      const setFiles = files => {
        const transfer = new DataTransfer();
        [...files].slice(0,maxFiles).forEach(file => transfer.items.add(file));
        input.files = transfer.files;
        render();
      };
      const render = () => {
        const files=[...input.files];
        box.classList.toggle('has-file',files.length>0);
        box.classList.remove('is-invalid');
        if (list) {
          list.replaceChildren(); list.classList.toggle('d-none',files.length===0);
          files.forEach(file=>{
            const row=document.createElement('div'); row.className='resource-file-row';
            const icon=document.createElement('i'); icon.className=`bi ${file.name.toLowerCase().endsWith('.pdf')?'bi-file-pdf text-danger':file.name.toLowerCase().endsWith('.docx')?'bi-file-earmark-word text-primary':'bi-file-earmark-ppt text-warning'}`;
            const label=document.createElement('span'); label.className='resource-file-name'; label.textContent=file.name;
            const size=document.createElement('small'); size.textContent=humanSize(file.size);
            row.append(icon,label,size); list.append(row);
          });
        }
        const count=$('[data-file-count]',box); if(count)count.textContent=files.length?`${files.length} of ${maxFiles} selected`:'No files selected';
      };
      const validate = files => {
        if(files.length>maxFiles)return `Select no more than ${maxFiles} files at once.`;
        for(const file of files){
          const ext=(file.name.split('.').pop()||'').toLowerCase();
          if(!allowed.includes(ext))return `${file.name}: choose PDF, DOCX, PPT or PPTX.`;
          if(file.size>maxBytes)return `${file.name}: each file must be 30 MB or smaller.`;
          if(file.size===0)return `${file.name}: the selected file is empty.`;
        }
        return '';
      };
      input.addEventListener('change',()=>{
        const files=[...input.files],error=validate(files);
        if(error){input.value='';render();box.classList.add('is-invalid');const msg=$('[data-upload-error]',box);if(msg)msg.textContent=error;else window.alert(error);return;}
        render();
      });
      box.addEventListener('dragover',event=>{event.preventDefault();box.classList.add('is-dragover');});
      box.addEventListener('dragleave',event=>{if(!box.contains(event.relatedTarget))box.classList.remove('is-dragover');});
      box.addEventListener('drop',event=>{
        event.preventDefault();box.classList.remove('is-dragover');
        const dropped=[...(event.dataTransfer?.files||[])];
        if(!dropped.length)return;
        const error=validate(dropped);
        if(error){box.classList.add('is-invalid');const msg=$('[data-upload-error]',box);if(msg)msg.textContent=error;else window.alert(error);return;}
        const existing=[...input.files];
        const combined=[...existing,...dropped];
        const unique=combined.filter((f,i,a)=>a.findIndex(x=>x.name===f.name&&x.size===f.size&&x.lastModified===f.lastModified)===i);
        const combinedError=validate(unique);
        if(combinedError){box.classList.add('is-invalid');const msg=$('[data-upload-error]',box);if(msg)msg.textContent=combinedError;else window.alert(combinedError);return;}
        setFiles(unique);
      });
      box.addEventListener('keydown',event=>{if((event.key==='Enter'||event.key===' ')&&event.target===box){event.preventDefault();input.click();}});
      form?.addEventListener('submit',event=>{
        const files=[...input.files],error=validate(files);
        const required=box.dataset.required==='true';
        if(error||(required&&!files.length)){
          event.preventDefault();box.classList.add('is-invalid');
          const msg=$('[data-upload-error]',box);if(msg)msg.textContent=error||'Select at least one file to upload.';
          box.scrollIntoView({behavior:'smooth',block:'center'});
        }
      });
      render();
    });
  }

  function initAdminModals(root=document){
    const resourceModal=$('#editResourceModal',root);
    if(resourceModal&&!resourceModal.dataset.bound){resourceModal.dataset.bound='1';resourceModal.addEventListener('show.bs.modal',event=>{
      const t=event.relatedTarget;if(!t)return;const f=$('#editResourceForm',resourceModal);f.action=t.dataset.updateUrl||'';
      $('#editResourceTitle',resourceModal).value=t.dataset.title||'';$('#editResourceDescription',resourceModal).value=t.dataset.description||'';
      $('#editResourceScheme',resourceModal).value=t.dataset.scheme||'ALL';$('#editResourceBranch',resourceModal).value=t.dataset.branch||'ALL';
      $('#editResourceSemester',resourceModal).value=t.dataset.semester||'0';$('#editResourceStatus',resourceModal).value=t.dataset.status||'draft';
    });}
    const noteModal=$('#editNoteModal',root);
    if(noteModal&&!noteModal.dataset.bound){noteModal.dataset.bound='1';noteModal.addEventListener('show.bs.modal',event=>{
      const t=event.relatedTarget;if(!t)return;const f=$('#editNoteForm',noteModal);f.action=t.dataset.updateUrl||'';
      $('#editNoteTitle',noteModal).value=t.dataset.title||'';$('#editNoteBody',noteModal).value=t.dataset.body||'';
      $('#editNoteScheme',noteModal).value=t.dataset.scheme||'ALL';$('#editNoteBranch',noteModal).value=t.dataset.branch||'ALL';
      $('#editNoteSemester',noteModal).value=t.dataset.semester||'0';$('#editNoteStatus',noteModal).value=t.dataset.status||'draft';
      const ids=JSON.parse(t.dataset.attachmentIds||'[]'),names=JSON.parse(t.dataset.attachmentNames||'[]'),target=$('#editNoteAttachments',noteModal);target.replaceChildren();
      if(!ids.length){target.textContent='No attachments currently stored.';}
      else ids.forEach((id,i)=>{const label=document.createElement('label');label.className='d-flex align-items-center gap-2 py-1';const check=document.createElement('input');check.type='checkbox';check.className='form-check-input mt-0';check.name='remove_attachment_ids';check.value=id;const text=document.createElement('span');text.textContent=`Remove ${names[i]||'attachment'}`;label.append(check,text);target.append(label);});
      const picker=$('#edit_note_files',noteModal);if(picker){picker.value='';picker.dispatchEvent(new Event('change',{bubbles:true}));}
    });}
    const del=$('#deleteConfirmModal',root);
    if(del&&!del.dataset.bound){del.dataset.bound='1';del.addEventListener('show.bs.modal',event=>{const t=event.relatedTarget;if(!t)return;$('#deleteConfirmForm',del).action=t.dataset.deleteUrl||'';$('#deleteConfirmName',del).textContent=t.dataset.deleteTitle||'this item';});}
    const subjectDel=$('#deleteSubjectModal',root);
    if(subjectDel&&!subjectDel.dataset.bound){
      subjectDel.dataset.bound='1';
      const deleteForm=$('#deleteSubjectForm',subjectDel);
      subjectDel.addEventListener('show.bs.modal',event=>{
        const trigger=event.relatedTarget;
        const targetUrl=trigger?.dataset.deleteUrl||'';
        if(!targetUrl){event.preventDefault();return;}
        try {
          const parsedUrl=new URL(targetUrl,window.location.href);
          if(parsedUrl.origin!==window.location.origin || !parsedUrl.pathname.startsWith('/admin/subjects/')){event.preventDefault();return;}
          deleteForm.action=parsedUrl.href;
          deleteForm.dataset.deleteReady='1';
          $('#deleteSubjectName',subjectDel).textContent=trigger.dataset.deleteTitle||'this subject';
        } catch (_) { event.preventDefault(); }
      });
      deleteForm?.addEventListener('submit',event=>{
        if(deleteForm.dataset.deleteReady!=='1' || !deleteForm.action){event.preventDefault();}
      });
      subjectDel.addEventListener('hidden.bs.modal',()=>{
        if(deleteForm){deleteForm.dataset.deleteReady='0';deleteForm.action='';}
      });
    }
  }

  function initSubjectEditModal(root = document) {
    const modal = $('#editSubjectModal', root);
    if (!modal || modal.dataset.bound) return;
    modal.dataset.bound = '1';
    modal.addEventListener('show.bs.modal', event => {
      const trigger = event.relatedTarget;
      if (!trigger) return;
      const form = $('#editSubjectForm', modal);
      form.action = trigger.dataset.updateUrl || '';
      $('#editSubjectCodeLabel', modal).textContent = `${trigger.dataset.courseCode || ''} · Update course details and classification`;
      $('#editCourseTitle', modal).value = trigger.dataset.courseTitle || '';
      $('#editCredits', modal).value = trigger.dataset.credits || '0';
      $('#editInternalMax', modal).value = trigger.dataset.internalMax || '0';
      $('#editExternalMax', modal).value = trigger.dataset.externalMax || '0';
      $('#editElectiveGroup', modal).value = trigger.dataset.electiveGroup || '';
      $('#editSortOrder', modal).value = trigger.dataset.sortOrder || '0';
      $('#editSubjectActive', modal).checked = trigger.dataset.active === '1';
    });
    modal.addEventListener('hidden.bs.modal', () => {
      $('#editSubjectForm', modal)?.classList.remove('was-validated');
    });
    $('#editSubjectForm', modal)?.addEventListener('submit', event => {
      const form = event.currentTarget;
      if (!form.checkValidity()) { event.preventDefault(); event.stopPropagation(); form.classList.add('was-validated'); }
    });
  }

  function initSidebar(root = document) {
    const toggle = $('[data-sidebar-toggle]', root);
    const sidebar = $('.sidebar, .admin-sidebar', root);
    const shade = $('[data-sidebar-shade]', root);
    const close = () => {
      sidebar?.classList.remove('show'); shade?.classList.remove('show');
      toggle?.setAttribute('aria-expanded', 'false');
    };
    toggle?.setAttribute('aria-expanded', 'false');
    toggle?.addEventListener('click', () => {
      const open = sidebar?.classList.toggle('show') ?? false;
      shade?.classList.toggle('show', open); toggle?.setAttribute('aria-expanded', String(open));
    });
    shade?.addEventListener('click', close);
    sidebar?.querySelectorAll('a').forEach(link => link.addEventListener('click', close));
    document.addEventListener('keydown', event => { if (event.key === 'Escape') close(); });
  }

  function initMarks(root = document) {
    $$('[data-mark-input]', root).forEach(input => {
      if (input.dataset.markBound) return;
      input.dataset.markBound = '1';
      const update = () => {
        const max = Number(input.dataset.max || input.max || 0);
        const value = input.value.trim();
        input.setCustomValidity(value !== '' && (!Number.isFinite(Number(value)) || Number(value) < 0 || Number(value) > max) ? `Enter a mark from 0 to ${max}.` : '');
        const row = input.closest('tr'); if (!row) return;
        const fields = $$('[data-mark-input]', row);
        const entered = fields.some(field => field.value.trim() !== '');
        const total = fields.reduce((sum, field) => sum + (field.value.trim() === '' ? 0 : Number(field.value)), 0);
        const totalMax = fields.reduce((sum, field) => sum + Number(field.dataset.max || field.max || 0), 0);
        const totalCell = $('[data-total-cell]', row), gradeCell = $('[data-grade-tag]', row), gpCell = $('[data-gp-cell]', row);
        if (!entered) { if (totalCell) totalCell.textContent = '—'; if (gradeCell) gradeCell.textContent = '—'; if (gpCell) gpCell.textContent = '—'; return; }
        if (totalCell) totalCell.textContent = `${Number.isInteger(total) ? total : total.toFixed(2)} / ${totalMax}`;
        const complete = fields.every(field => Number(field.dataset.max || field.max || 0) === 0 || field.value.trim() !== '');
        if (!complete) { if (gradeCell) gradeCell.textContent = 'Pending'; if (gpCell) gpCell.textContent = '—'; return; }
        const pct = totalMax ? total / totalMax * 100 : 0;
        const band = [[90,'O',10],[80,'A+',9],[70,'A',8],[60,'B+',7],[55,'B',6],[50,'C',5],[0,'F',0]].find(item => pct >= item[0]);
        if (gradeCell) gradeCell.textContent = band[1]; if (gpCell) gpCell.textContent = band[2];
      };
      input.addEventListener('input', update);
    });
  }

  async function initUsn(root = document) {
    const input = $('#usn', root); if (!input || input.dataset.usnBound) return;
    input.dataset.usnBound = '1';
    try {
      const load = name => fetch(`/static/data/${name}.json`, { cache: 'force-cache' }).then(response => { if (!response.ok) throw new Error(`${name} master data unavailable`); return response.json(); });
      const [colleges, branches, programmes] = await Promise.all([load('colleges'), load('branches'), load('courses')]);
      const preview = $('#usnPreview', root);
      const patterns = [
        {name:'M.Tech',re:/^[1-4][A-Z]{2}\d{2}[A-Z]{3}\d{2}$/,branch:value=>value.substring(5,8),programme:'MT'},
        {name:'MBA',re:/^[1-4][A-Z]{2}\d{2}BA\d{3}$/,branch:()=> 'BA',programme:'MB'},
        {name:'MCA',re:/^[1-4][A-Z]{2}\d{2}MC\d{3}$/,branch:()=> 'MC',programme:'MC'}
      ];
      const validate = () => {
        input.value = input.value.toUpperCase().replace(/\s+/g,'');
        const value=input.value, pattern=patterns.find(item=>item.re.test(value));
        const cc=value.substring(1,3), bc=pattern?pattern.branch(value):'';
        const valid=!!pattern && !!colleges[cc] && (pattern.name!=='M.Tech' || !!branches[bc]);
        input.setCustomValidity(value && !valid ? 'Enter a valid PG USN with a recognized college and branch code.' : '');
        if (preview) {
          preview.classList.toggle('d-none',!valid);
          if (valid) {
            $('#previewCollege',root).textContent=colleges[cc];
            $('#previewBranch',root).textContent=pattern.name==='M.Tech'?branches[bc]:(programmes[pattern.programme]||pattern.name);
            $('#previewProgramme',root).textContent=programmes[pattern.programme]||pattern.name;
          }
        }
      };
      input.addEventListener('input',validate); input.addEventListener('blur',validate);
      input.form?.addEventListener('submit',event=>{validate();if(!input.checkValidity()){event.preventDefault();input.reportValidity();}});
    } catch(error) { console.error('VTU USN master data could not be loaded:',error); }
  }

  function initPhone(root = document) {
    $$('.phone-control',root).forEach(field=>{
      if(field.dataset.phoneBound || !window.intlTelInput) return;
      field.dataset.phoneBound='1';
      const iti=window.intlTelInput(field,{initialCountry:'in',separateDialCode:true,nationalMode:true,preferredCountries:['in','us','gb','ae','ca','au'],utilsScript:'https://cdn.jsdelivr.net/npm/intl-tel-input@25.3.1/build/js/utils.js'});
      const form=field.form, hidden=form?.querySelector('input[name="phone_e164"]');
      if(hidden?.value && !field.value.trim()) iti.setNumber(hidden.value);
      const getNational=()=>{let digits=field.value.replace(/\D/g,'');if(digits.length===12&&digits.startsWith('91'))digits=digits.slice(2);if(digits.length===11&&digits.startsWith('0'))digits=digits.slice(1);return digits;};
      const validate=async()=>{
        const country=iti.getSelectedCountryData(); let valid=false, normalized='';
        if(country.iso2==='in') {
          const national=getNational(); valid=/^[6-9]\d{9}$/.test(national); if(valid) normalized='+91'+national;
        } else {
          try { if(iti.promise) await iti.promise; valid=iti.isValidNumber(); if(valid) normalized=iti.getNumber(); }
          catch { valid=false; }
        }
        field.setCustomValidity(valid?'':'Enter a valid mobile number for the selected country.');
        if(hidden) hidden.value=valid?normalized:'';
        return valid;
      };
      field.addEventListener('input',()=>{field.setCustomValidity('');if(hidden)hidden.value='';});
      field.addEventListener('countrychange',()=>{field.setCustomValidity('');if(hidden)hidden.value='';});
      field.addEventListener('blur',()=>{validate();});
      form?.addEventListener('submit',async event=>{
        if(form.dataset.phoneResubmitting==='1'){form.dataset.phoneResubmitting='0';return;}
        // Submit validation is synchronous for India and awaits the utility bundle elsewhere.
        const country=iti.getSelectedCountryData();
        if(country.iso2==='in') {
          const national=getNational(), valid=/^[6-9]\d{9}$/.test(national);
          field.setCustomValidity(valid?'':'Enter a valid 10-digit Indian mobile number.');
          if(hidden)hidden.value=valid?'+91'+national:'';
          if(!valid){event.preventDefault();field.reportValidity();}
        } else {
          event.preventDefault(); const valid=await validate();
          if(valid){form.dataset.phoneResubmitting='1';form.requestSubmit();} else field.reportValidity();
        }
      });
    });
  }

  function initPasswordToggles(root = document) {
    $$('[data-password-toggle]', root).forEach(button => {
      if (button.dataset.passwordToggleBound) return;
      button.dataset.passwordToggleBound = '1';
      button.addEventListener('click', () => {
        const input = document.getElementById(button.dataset.passwordToggle);
        if (!input) return;
        const reveal = input.type === 'password';
        input.type = reveal ? 'text' : 'password';
        button.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
        button.setAttribute('aria-pressed', String(reveal));
        const icon = $('i', button);
        if (icon) icon.className = reveal ? 'bi bi-eye-slash' : 'bi bi-eye';
        input.focus({ preventScroll: true });
      });
    });
  }

  function initPhoto(root = document) {
    const input=$('#profile_photo',root); if(!input || input.dataset.photoBound)return;
    input.dataset.photoBound='1';
    const name=$('#profileFileName',root), preview=$('#profilePhotoPreview',root), clear=$('#clearProfilePhoto',root);
    let previewUrl=null;
    const resetPreview=()=>{
      if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null;}
      if(name)name.textContent='No new photo selected';
      if(clear)clear.hidden=true;
      if(preview){const existing=preview.dataset.existingSrc;
        if(existing){preview.innerHTML=`<img src="${existing}" alt="Current profile photo">`;}
        else preview.innerHTML='<span class="profile-upload-placeholder"><i class="bi bi-person-circle"></i></span>';
      }
    };
    if(preview){const img=$('img',preview);if(img)preview.dataset.existingSrc=img.getAttribute('src');}
    input.addEventListener('change',()=>{
      const file=input.files?.[0]; input.setCustomValidity('');
      if(!file){resetPreview();return;}
      const allowed=['image/jpeg','image/png','image/webp'];
      if(!allowed.includes(file.type)){input.setCustomValidity('Choose a valid JPG, PNG or WEBP image.');input.reportValidity();input.value='';resetPreview();return;}
      if(file.size>3*1024*1024){input.setCustomValidity('Choose an image smaller than 3 MB.');input.reportValidity();input.value='';resetPreview();return;}
      if(previewUrl)URL.revokeObjectURL(previewUrl);
      previewUrl=URL.createObjectURL(file);
      if(name)name.textContent=file.name;
      if(preview)preview.innerHTML=`<img src="${previewUrl}" alt="Selected profile photo preview">`;
      if(clear)clear.hidden=false;
    });
    clear?.addEventListener('click',()=>{input.value='';input.setCustomValidity('');resetPreview();});
  }

  function initPage(root=document) {
    const year=$('[data-year]',root); if(year) year.textContent=new Date().getFullYear();
    initAlerts(root); initSidebar(root); initAdminFilePickers(root); initAdminModals(root); initSubjectEditModal(root); initMarks(root); initUsn(root); initPhone(root); initPhoto(root); initPasswordToggles(root);
  }

  // Smooth same-origin navigation: swap only the content region, not the whole document.
  // Forms still submit normally (including login, marks, profile uploads and logout).
  let navigating=false;
  async function navigate(url,push=true) {
    if(navigating)return; navigating=true; document.documentElement.classList.add('is-navigating');
    try {
      const response=await fetch(url,{headers:{'X-Portal-Navigation':'1'},credentials:'same-origin',cache:'no-store'});
      if(!response.ok || response.redirected && new URL(response.url).origin!==location.origin) throw new Error('Navigation failed');
      const html=await response.text(), parsed=new DOMParser().parseFromString(html,'text/html');
      if ($('.auth-layout',parsed) || $('.admin-login-wrap',parsed)) throw new Error('Authentication boundary');
      const current=$('#page-content'), incoming=$('#page-content',parsed);
      if(!current || !incoming) throw new Error('Page shell unavailable');
      current.replaceWith(incoming);
      document.title=parsed.title || document.title;
      const newHeading=$('.topbar-heading strong',parsed) || $('.admin-topbar strong',parsed), heading=$('.topbar-heading strong') || $('.admin-topbar strong');
      if(newHeading&&heading)heading.textContent=newHeading.textContent;
      const target=new URL(response.url,location.href);
      if(push)history.pushState({},'',target.pathname+target.search+target.hash);
      $$('[data-nav]').forEach(link=>link.classList.toggle('active',new URL(link.href).pathname===target.pathname));
      window.scrollTo(0,0);
      initPage(incoming);
    } catch(error) { location.assign(url); }
    finally { navigating=false; document.documentElement.classList.remove('is-navigating'); }
  }
  document.addEventListener('click',event=>{
    const link=event.target.closest('a[href]'); if(!link)return;
    if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    if(link.target||link.hasAttribute('download')||link.dataset.noSpa!==undefined)return;
    const url=new URL(link.href,location.href);
    if(url.origin!==location.origin||url.pathname.startsWith('/static/')||url.hash&&url.pathname===location.pathname)return;
    if(link.closest('.dropdown-menu') && !link.matches('[data-spa]'))return;
    if(!$('#page-content'))return;
    event.preventDefault();navigate(url.href,true);
  });
  window.addEventListener('popstate',()=>navigate(location.href,false));
  document.addEventListener('DOMContentLoaded',()=>{
    initPage();
    if('serviceWorker'in navigator && location.protocol!=='file:') navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
  });
})();
