const e = (msg.error && msg.error.message) || 'erro desconhecido';
flow.set('ex_lastError', 'Erro no banco: ' + e);
node.warn('doppler_study: ' + e + ' | query: ' + String(msg.query || '').slice(0, 200));
return {};
