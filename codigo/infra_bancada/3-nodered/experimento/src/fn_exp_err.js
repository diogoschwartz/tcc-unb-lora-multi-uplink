msg.statusCode = 500;
msg.payload = 'Erro ao consultar o banco: ' + ((msg.error && msg.error.message) || '');
msg.headers = { 'Content-Type': 'text/plain; charset=utf-8' };
return msg;
