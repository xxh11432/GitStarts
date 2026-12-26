package com.githubstars.controller;

import com.githubstars.dto.Interview.Last;
import com.githubstars.dto.SkillBookmark;
import com.githubstars.entity.InterviewBank;
import com.githubstars.entity.InterviewQuestion;
import com.githubstars.entity.RepoStarSnapshot;
import com.githubstars.entity.UserQuestionProgress;
import com.githubstars.mapper.*;
import com.githubstars.security.GithubOAuth2UserService;
import com.githubstars.security.MobilePrincipal;
import com.githubstars.security.OAuth2LoginSuccessHandler;
import com.githubstars.security.SecurityConfig;
import com.githubstars.service.*;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextImpl;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.List;

import static org.hamcrest.Matchers.nullValue;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@WebMvcTest({InterviewController.class, SkillBookmarkController.class, RepoController.class})
@Import({SecurityConfig.class, InterviewService.class, SkillBookmarkService.class, SnapshotService.class})
class EcosystemWebTest {
    @Autowired MockMvc mvc;
    @MockitoBean GithubOAuth2UserService oauth;
    @MockitoBean OAuth2LoginSuccessHandler success;
    @MockitoBean UserMapper users;
    @MockitoBean InterviewMapper catalog;
    @MockitoBean UserInterviewMapper interviews;
    @MockitoBean SkillBookmarkMapper skills;
    @MockitoBean RepoService repos;
    @MockitoBean RankService rank;
    @MockitoBean RepoStarSnapshotMapper snapshots;
    @MockitoBean RepositoryMapper repositories;
    @MockitoBean com.githubstars.collector.GithubClient github;
    @MockitoBean TransactionTemplate transactions;

    private static final String BOOKMARKS = "/me/skills/bookmarks";
    private static final String SKILL = BOOKMARKS + "/anthropics/skills";
    private static final String PROGRESS = "/me/interview/progress/mysql-stock";
    private static final String LAST = "/me/interview/last";
    private final MockHttpSession session = new MockHttpSession();

    @BeforeEach void login() {
        when(users.existsById(17L)).thenReturn(true);
        var auth = UsernamePasswordAuthenticationToken.authenticated(new MobilePrincipal(17L, "test", null),
                null, List.of());
        session.setAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY,
                new SecurityContextImpl(auth));
    }

    private MockHttpServletRequestBuilder csrf(MockHttpServletRequestBuilder request) {
        return request.cookie(new Cookie("XSRF-TOKEN", "token")).header("X-XSRF-TOKEN", "token");
    }

    private MockHttpServletRequestBuilder write(String path, String body) {
        return csrf(put(path)).session(session).contentType("application/json").content(body);
    }

    @ParameterizedTest
    @CsvSource({"7,7", "30,30", "90,90", "0,30", "-1,30", "91,30", "bad,30"})
    void publicHistoryUsesInclusiveShanghaiWindow(String requested, int days) throws Exception {
        var today = LocalDate.now(ZoneId.of("Asia/Shanghai"));
        when(repositories.idByFullName("a/b")).thenReturn(42L);
        when(snapshots.series(42L, today.minusDays(days - 1L)))
                .thenReturn(List.of(new RepoStarSnapshot(42, today, 48100, 16100, 18)));
        mvc.perform(get("/repos/a/b/history").param("days", requested)).andExpect(status().isOk())
                .andExpect(jsonPath("$.fullName").value("a/b")).andExpect(jsonPath("$.days").value(days))
                .andExpect(jsonPath("$.points[0].date").value(today.toString()))
                .andExpect(jsonPath("$.points[0].stars").value(48100))
                .andExpect(jsonPath("$.points[0].forks").value(16100))
                .andExpect(jsonPath("$.points[0].openIssues").value(18));
    }

    @Test void noSyntheticHistoryAndUnknownRepoIsDistinct() throws Exception {
        when(repositories.idByFullName("a/b")).thenReturn(42L);
        when(repositories.idByFullName("a/missing")).thenReturn(null);
        mvc.perform(get("/repos/a/b/history")).andExpect(status().isOk())
                .andExpect(jsonPath("$.days").value(30)).andExpect(jsonPath("$.points").isEmpty());
        mvc.perform(get("/repos/a/missing/history")).andExpect(status().isNotFound());
    }

    @Test void publicBanksAndQuestionSearchReturnTypedArrays() throws Exception {
        when(catalog.banks()).thenReturn(List.of(new InterviewBank("mysql", "MySQL", "后端", "[\"后端\"]",
                "grid", "db", "teal", "数据库", 1, 5, 1, 2, 2)));
        mvc.perform(get("/interview/banks")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].tags[0]").value("后端")).andExpect(jsonPath("$[0].questionCount").value(5))
                .andExpect(jsonPath("$[0].hardCount").value(2));
        var q = new InterviewQuestion("mysql-stock", "mysql", 4, "库存", "MEDIUM", true, "scenario",
                "[]", "条件更新", "[\"核对行数\"]", "", "如何重试？", "[\"幂等\"]", "mysql/mysql-server");
        when(catalog.questions(null, "mysql", null, null)).thenReturn(List.of(q));
        mvc.perform(get("/interview/banks/mysql/questions")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].isFeatured").value(true)).andExpect(jsonPath("$[0].seq").value(4))
                .andExpect(jsonPath("$[0].oralChecklist[0]").value("幂等"));
        when(catalog.questions("库存", "mysql", "后端", "scenario")).thenReturn(List.of(q));
        mvc.perform(get("/interview/questions").param("q", " 库存 ").param("category", "后端")
                        .param("sourceKind", "scenario").param("bankId", "mysql"))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].bullets[0]").value("核对行数"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"q", "bankId", "category", "sourceKind"})
    void longFiltersRejected(String key) throws Exception {
        mvc.perform(get("/interview/questions").param(key, "x".repeat(101))).andExpect(status().isBadRequest());
        verifyNoInteractions(catalog);
    }

    @Test void privateEndpointsRequireLoginAndWritesRequireCsrf() throws Exception {
        for (String path : List.of(BOOKMARKS, "/me/interview/state")) {
            mvc.perform(get(path)).andExpect(status().isUnauthorized());
        }
        for (String path : List.of(PROGRESS, LAST, SKILL, "/interview/banks", "/interview/questions")) {
            mvc.perform(csrf(put(path))).andExpect(status().isUnauthorized());
            mvc.perform(put(path).session(session)).andExpect(status().isForbidden());
        }
        mvc.perform(csrf(delete(SKILL))).andExpect(status().isUnauthorized());
        mvc.perform(delete(SKILL).session(session)).andExpect(status().isForbidden());
        verifyNoInteractions(skills, catalog, interviews);
    }

    @Test void progressAndResumeUseAuthenticatedUserAndCanonicalBank() throws Exception {
        mvc.perform(get("/me/interview/state").session(session)).andExpect(status().isOk())
                .andExpect(jsonPath("$.progress").isEmpty()).andExpect(jsonPath("$.lastBankId").value(nullValue()))
                .andExpect(jsonPath("$.resumeDismissed").value(false));
        when(catalog.findQuestion("mysql-stock")).thenReturn(new InterviewMapper.QuestionRef("mysql-stock", "mysql", 2));
        var row = new UserQuestionProgress("mysql-stock", "mysql", true, false, "FUZZY", "[1]", null);
        when(interviews.find(17L, "mysql-stock")).thenReturn(row);
        mvc.perform(write(PROGRESS, """
                {"userId":99,"bankId":"other","favorite":true,"mastery":"FUZZY","checkedPoints":[1]}
                """)).andExpect(status().isOk()).andExpect(jsonPath("$.checkedPoints[0]").value(1))
                .andExpect(jsonPath("$.bankId").value("mysql"));
        verify(interviews).save(17L, row);
        mvc.perform(write(LAST, """
                {"lastBankId":"mysql","lastQuestionId":"mysql-stock","resumeDismissed":true}
                """)).andExpect(status().isOk());
        var last = new Last("mysql", "mysql-stock", true);
        verify(interviews).saveLast(17L, last);
        when(interviews.last(17L)).thenReturn(last);
        when(interviews.progress(17L)).thenReturn(List.of(row));
        mvc.perform(get("/me/interview/state").session(session)).andExpect(status().isOk())
                .andExpect(jsonPath("$.progress[0].favorite").value(true))
                .andExpect(jsonPath("$.lastQuestionId").value("mysql-stock"))
                .andExpect(jsonPath("$.resumeDismissed").value(true));
    }

    @Test void invalidProgressNeverWrites() throws Exception {
        mvc.perform(write(PROGRESS, "{\"mastery\":\"NONE\"}")).andExpect(status().isBadRequest());
        when(catalog.findQuestion("mysql-stock")).thenReturn(new InterviewMapper.QuestionRef("mysql-stock", "mysql", 2));
        for (String points : List.of("[-1]", "[2]", "[null]", "[1,1]", "[0.5]", "[\"0\"]", "true")) {
            mvc.perform(write(PROGRESS, "{\"mastery\":\"NONE\",\"checkedPoints\":" + points + "}"))
                    .andExpect(status().isBadRequest());
        }
        mvc.perform(write(PROGRESS, "{\"mastery\":\"OK\"}")).andExpect(status().isBadRequest());
        mvc.perform(write(LAST, """
                {"lastBankId":"redis","lastQuestionId":"mysql-stock"}
                """)).andExpect(status().isBadRequest());
        verifyNoInteractions(interviews);
    }

    @Test void bookmarksAreUserScopedAndDeleteIsIdempotent() throws Exception {
        var bookmark = new SkillBookmark("anthropics/skills", null, LocalDateTime.now());
        when(skills.find(17L, bookmark.fullName())).thenReturn(bookmark);
        when(skills.list(17L)).thenReturn(List.of(bookmark));
        mvc.perform(csrf(put(SKILL)).session(session)).andExpect(status().isOk())
                .andExpect(jsonPath("$.repoId").value(nullValue()));
        verify(skills).save(17L, bookmark.fullName());
        mvc.perform(get(BOOKMARKS).session(session)).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].fullName").value(bookmark.fullName()));
        for (int i = 0; i < 2; i++) mvc.perform(csrf(delete(SKILL)).session(session)).andExpect(status().isOk());
        verify(skills, times(2)).delete(17L, bookmark.fullName());
    }

    @ParameterizedTest
    @ValueSource(strings = {"a--b/test", "-abc/test", "bad_owner/test", "a/b@d"})
    void rejectInvalidNames(String name) throws Exception {
        String path = BOOKMARKS + "/" + name;
        mvc.perform(csrf(put(path)).session(session)).andExpect(status().isBadRequest());
        mvc.perform(csrf(delete(path)).session(session)).andExpect(status().isBadRequest());
        verifyNoInteractions(skills);
    }
}
