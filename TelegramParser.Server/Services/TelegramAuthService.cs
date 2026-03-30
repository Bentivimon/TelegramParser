using TelegramParser.Server.Configurations;
using TelegramParser.Server.DB.UnitOfWork;
using TelegramParser.Server.Models;
using TelegramParser.Server.Services.Interfaces;
using WTelegram;

namespace TelegramParser.Server.Services
{
    public class TelegramAuthService : ITelegramAuthService
    {
        private readonly TelegramAuthConfiguration _authConfig;
        private readonly List<TelegramClientModel> _clients;

        public TelegramAuthService(IConfiguration configuration)
        {
            _authConfig = configuration.GetSection("TelegramAuth").Get<TelegramAuthConfiguration>()
                ?? throw new InvalidOperationException("TelegramAuth configuration is missing.");

            _clients = new List<TelegramClientModel>();
        }

        public async Task<object> LoginWithPhoneAsync(string phone, CancellationToken ct)
        {
            _clients.RemoveAll(x => x.PhoneNumber == phone);

            var client = new Client(_authConfig.AppId, _authConfig.AppHash);
            var result = await client.Login(phone);

            string sessionId = Guid.NewGuid().ToString();
            _clients.Add(new TelegramClientModel(client, sessionId, phone));

            if (result == null)
                return new { sessionId, status = "authorized" };
            if (result is string str && str == "verification_code")
                return new { sessionId, status = "need_code" };
            if (result is string str1 && str1 == "password")
                return new { sessionId, status = "need_password" };

            return new { sessionId, status = "unknown" };
        }

        public async Task<object> LoginWithCodeAsync(string sessionId, string code, CancellationToken ct)
        {
            var clientModel = _clients.FirstOrDefault(x => x.SessionId == sessionId);
            if (clientModel == null)
                return new { status = "error", message = "Session not found" };

            var result = await clientModel.Client.Login(code);

            if (result == null)
                return new { status = "authorized" };
            if (result is string str && str == "password")
                return new { status = "need_password" };

            return new { status = "unknown" };
        }

        public async Task<object> LoginWithPasswordAsync(string sessionId, string password, CancellationToken ct)
        {
            var clientModel = _clients.FirstOrDefault(x => x.SessionId == sessionId);
            if (clientModel == null)
                return new { status = "error", message = "Session not found" };

            var result = await clientModel.Client.Login(password);

            if (result == null)
                return new { status = "authorized" };

            return new { status = "unknown" };
        }

        public TelegramClientModel? GetClientBySessionId(string sessionId)
        {
            return _clients.FirstOrDefault(x => x.SessionId == sessionId);
        }

    }
}
