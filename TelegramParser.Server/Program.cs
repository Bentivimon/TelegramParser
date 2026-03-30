using TelegramParser.Server.Extensions;

var builder = WebApplication.CreateBuilder(args);

// register services and middleware
builder.AddApplicationServices();

var app = builder.Build();

// initialize database (migrations, stored procedures)
app.InitializeDatabase();

if (app.Environment.IsDevelopment())
    app.ConfigureSwaggerForDevelopment();

app.UseAuthentication();
app.UseAuthorization();

app.MapControllers();

app.Run();

