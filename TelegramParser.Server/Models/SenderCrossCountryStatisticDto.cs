namespace TelegramParser.Server.Models
{
    public class SenderCrossCountryStatisticDto
    {
        public long SenderId { get; set; }

        public int UaCommentsCount { get; set; }

        public int RuCommentsCount { get; set; }
    }
}
