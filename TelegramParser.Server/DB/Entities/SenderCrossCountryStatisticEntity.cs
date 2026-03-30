namespace TelegramParser.Server.DB.Entities
{
    public class SenderCrossCountryStatisticEntity
    {
        public long Id { get; set; }

        public long SenderId { get; set; }

        public int UaCommentsCount { get; set; }

        public int RuCommentsCount { get; set; }
    }
}
