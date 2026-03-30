using WTelegram;

namespace TelegramParser.Server.Models
{
    public class TelegramClientModel
    {
        public TelegramClientModel(Client client, string sessionId, string phoneNumber)
        {
            Client = client;
            SessionId = sessionId;
            PhoneNumber = phoneNumber;
        }

        public Client Client { get; set; }

        public string SessionId { get; set; }

        public string PhoneNumber { get; set; }
    }
}
