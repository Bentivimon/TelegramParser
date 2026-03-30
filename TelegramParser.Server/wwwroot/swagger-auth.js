function ensureSwaggerUiReady(callback) {
  if (window.ui && window.ui.getConfigs) {
    callback();
    return;
  }

  // try again after a short delay
  setTimeout(function() { ensureSwaggerUiReady(callback); }, 500);
}

ensureSwaggerUiReady(function() {
  // Add API key input to Swagger UI
  const input = document.createElement('input');
  input.id = 'input_apiKey';
  input.placeholder = 'Enter API key';
  input.style.margin = '5px';

  const btn = document.createElement('button');
  btn.innerText = 'Set API Key';
  btn.onclick = function() {
    const key = document.getElementById('input_apiKey').value;
    if (key) {
      const bearer = key;
      // Add request interceptor to include X-API-KEY header
      try {
        const orig = (window.ui.getConfigs && window.ui.getConfigs().requestInterceptor) || (req => req);
        // Set header for future requests
        window.ui.getConfigs().requestInterceptor = function(req) {
          req.headers = req.headers || {};
          req.headers['X-API-KEY'] = bearer;
          return orig(req);
        };
      } catch (e) {
        console.error('Failed to set API key interceptor', e);
      }
    }
  };

  const container = document.querySelector('.swagger-ui .topbar') || document.body;
  if (container) {
    const div = document.createElement('div');
    div.style.display = 'inline-block';
    div.style.marginLeft = '10px';
    div.appendChild(input);
    div.appendChild(btn);
    container.appendChild(div);
  }
});
