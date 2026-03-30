namespace TelegramParser.Server.DB.Entities
{
    public class CommentEntity
    {
        public long Id { get; set; }
        public string ChannelUserName { get; set; }
        public int PostId { get; set; }
        public int CommentId { get; set; }
        public DateTime CommentDate { get; set; }
        public string CommentText { get; set; }
        public long SenderId { get; set; }
        public string Country { get; set; }
    }
}
