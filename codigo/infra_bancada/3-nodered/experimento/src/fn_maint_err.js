flow.set('ex_maint_msg', { t: Date.now(), txt: 'Erro no banco: ' + ((msg.error && msg.error.message) || ''), ok: false });
return {};
