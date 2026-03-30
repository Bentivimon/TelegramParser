using TelegramParser.Server.Models;

namespace TelegramParser.Server.Services.Interfaces
{
    public interface ITelegramAuthService
    {
        Task<object> LoginWithPhoneAsync(string phone, CancellationToken ct);

        Task<object> LoginWithCodeAsync(string sessionId, string code, CancellationToken ct);

        Task<object> LoginWithPasswordAsync(string sessionId, string password, CancellationToken ct);

        TelegramClientModel? GetClientBySessionId(string sessionId);
    }
}
